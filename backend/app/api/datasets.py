from __future__ import annotations

import io
import json

import pandas as pd
from fastapi import APIRouter, Depends, UploadFile, File, HTTPException
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.db.models import Dataset, Transaction, FraudCluster, FraudSpike, ModelRun, ReviewCase
from app.core.synthetic_data import SyntheticDataGenerator, GeneratorConfig
from app.core.pipeline import run_full_analysis
from app.core.audit import log_event
from app.api.schemas import GenerateDatasetRequest, AnalyzeRequest, DatasetOut

router = APIRouter(prefix="/api/datasets", tags=["datasets"])

MAX_FILE_SIZE_MB = 50
ALLOWED_EXTENSIONS = {".csv", ".json", ".jsonl"}


def _parse_upload(filename: str, content: bytes) -> pd.DataFrame:
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(400, f"Unsupported file type '{ext}'. Allowed: {sorted(ALLOWED_EXTENSIONS)}")

    try:
        if ext == ".csv":
            return pd.read_csv(io.BytesIO(content))
        elif ext == ".json":
            data = json.loads(content)
            if isinstance(data, dict):
                # allow {"records": [...]} or {"transactions": [...]} wrapper shapes
                for key in ("records", "transactions", "data"):
                    if key in data and isinstance(data[key], list):
                        return pd.DataFrame(data[key])
                return pd.DataFrame([data])
            return pd.DataFrame(data)
        elif ext == ".jsonl":
            lines = content.decode("utf-8").strip().split("\n")
            return pd.DataFrame([json.loads(l) for l in lines if l.strip()])
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(400, f"Failed to parse {ext} file: {e}")


@router.post("/upload", response_model=DatasetOut)
async def upload_dataset(file: UploadFile = File(...), db: Session = Depends(get_db)):
    content = await file.read()
    size_mb = len(content) / (1024 * 1024)
    if size_mb > MAX_FILE_SIZE_MB:
        raise HTTPException(413, f"File too large ({size_mb:.1f}MB). Max is {MAX_FILE_SIZE_MB}MB.")

    df = _parse_upload(file.filename, content)
    if df is None or df.empty:
        raise HTTPException(400, "Uploaded file contains no records.")

    ext = "." + file.filename.rsplit(".", 1)[-1].lower()
    dataset = Dataset(filename=file.filename, file_type=ext.lstrip("."), num_records=len(df), status="uploaded")
    db.add(dataset)
    db.commit()
    db.refresh(dataset)

    # stash the raw parsed data in memory-backed storage: write to a per-dataset
    # parquet cache on disk so it survives across separate API calls.
    _cache_raw_df(dataset.id, df)

    log_event(db, "UPLOAD_CREATED", entity_id=dataset.id, dataset_id=dataset.id,
              new_state={"filename": file.filename, "num_records": len(df), "columns": list(df.columns)})

    return dataset


@router.post("/generate", response_model=DatasetOut)
async def generate_dataset(req: GenerateDatasetRequest, db: Session = Depends(get_db)):
    cfg = GeneratorConfig(**req.model_dump())
    gen = SyntheticDataGenerator(cfg)
    records = gen.generate()
    df = pd.DataFrame(records)

    dataset = Dataset(filename=f"synthetic_{cfg.num_records}_records.csv", file_type="synthetic",
                       num_records=len(df), status="uploaded")
    db.add(dataset)
    db.commit()
    db.refresh(dataset)

    _cache_raw_df(dataset.id, df)

    log_event(db, "UPLOAD_CREATED", entity_id=dataset.id, dataset_id=dataset.id,
              new_state={"source": "synthetic_generator", "config": req.model_dump(),
                         "scenario_summary": gen.summary()})

    return dataset


@router.get("/{dataset_id}", response_model=DatasetOut)
def get_dataset(dataset_id: str, db: Session = Depends(get_db)):
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise HTTPException(404, "Dataset not found")
    return dataset


@router.get("/{dataset_id}/quality")
def get_quality(dataset_id: str, db: Session = Depends(get_db)):
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise HTTPException(404, "Dataset not found")
    if not dataset.quality_report:
        raw_df = _load_raw_df(dataset.id)
        from app.core.schema_inference import infer_schema, apply_mapping
        from app.core.data_quality import run_data_quality_report
        schema = infer_schema(raw_df)
        mapped = apply_mapping(raw_df, schema)
        report, _ = run_data_quality_report(mapped)
        dataset.quality_report = report.as_dict()
        dataset.schema_mapping = schema.as_dict()
        dataset.unavailable_fields = schema.unavailable_fields
        dataset.status = "quality_checked"
        db.commit()
        log_event(db, "DATA_VALIDATED", entity_id=dataset.id, dataset_id=dataset.id,
                  new_state={"quality_score": report.quality_score})
    return {"quality_report": dataset.quality_report, "schema_mapping": dataset.schema_mapping,
            "unavailable_fields": dataset.unavailable_fields}


@router.post("/{dataset_id}/analyze")
def analyze_dataset(dataset_id: str, req: AnalyzeRequest, db: Session = Depends(get_db)):
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise HTTPException(404, "Dataset not found")

    raw_df = _load_raw_df(dataset.id)

    # idempotency guard: re-analyzing wipes prior derived rows for this dataset
    # (but never touches the immutable audit log) so results stay consistent.
    db.query(Transaction).filter(Transaction.dataset_id == dataset.id).delete()
    db.query(FraudCluster).filter(FraudCluster.dataset_id == dataset.id).delete()
    db.query(FraudSpike).filter(FraudSpike.dataset_id == dataset.id).delete()
    db.query(ModelRun).filter(ModelRun.dataset_id == dataset.id).delete()
    db.commit()

    try:
        result = run_full_analysis(db, dataset, raw_df, overrides=req.overrides,
                                    clean_strategy=req.clean_strategy, risk_threshold=req.risk_threshold)
    except Exception as e:
        dataset.status = "failed"
        dataset.error_message = str(e)
        db.commit()
        log_event(db, "OUTCOME_RECORDED", entity_id=dataset.id, dataset_id=dataset.id,
                  decision="failed", reason=str(e))
        raise HTTPException(500, f"Analysis failed: {e}")

    if dataset.status == "failed":
        raise HTTPException(422, dataset.error_message)

    ml_result = result.ml_result
    ml_summary = {"mode": ml_result.mode}
    if ml_result.mode == "supervised":
        ml_summary.update({
            "model_type": ml_result.model_type,
            "train_size": ml_result.train_size, "val_size": ml_result.val_size, "test_size": ml_result.test_size,
            "test_metrics": ml_result.test_metrics,
        })
    else:
        ml_summary["message"] = ml_result.message

    return {
        "dataset_id": dataset.id,
        "status": dataset.status,
        "ml_result": ml_summary,
        "exposure": result.exposure,
        "spikes_found": len(result.spikes.get("spikes", [])),
        "clusters_found": len(result.clusters.get("clusters", [])),
        "threshold_sweep": result.threshold_sweep,
    }


@router.get("/{dataset_id}/summary")
def get_summary(dataset_id: str, db: Session = Depends(get_db)):
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise HTTPException(404, "Dataset not found")

    txn_count = db.query(Transaction).filter(Transaction.dataset_id == dataset_id).count()
    cluster_count = db.query(FraudCluster).filter(FraudCluster.dataset_id == dataset_id).count()
    spike_count = db.query(FraudSpike).filter(FraudSpike.dataset_id == dataset_id).count()

    return {
        "dataset": DatasetOut.from_orm(dataset) if hasattr(DatasetOut, "from_orm") else dataset,
        "transaction_count": txn_count,
        "cluster_count": cluster_count,
        "spike_count": spike_count,
    }


@router.get("/{dataset_id}/exposure")
def get_exposure(dataset_id: str, db: Session = Depends(get_db)):
    """
    Dashboard-level financial exposure figures, computed directly from the
    persisted Transaction rows (risk_band / is_fraud / amount) rather than
    re-running the pipeline. Uses the same definitions as exposure_engine:
    ground-truth is_fraud when available, else risk_band HIGH/CRITICAL proxy.
    """
    dataset = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not dataset:
        raise HTTPException(404, "Dataset not found")

    txns = db.query(Transaction).filter(Transaction.dataset_id == dataset_id).all()
    if not txns:
        return {"message": "No transactions found for this dataset. Run analysis first."}

    has_labels = any(t.is_fraud is not None for t in txns)
    total_value = sum(t.amount or 0 for t in txns)
    total_count = len(txns)

    if has_labels:
        definition = "confirmed fraud label"
        fraud_txns = [t for t in txns if t.is_fraud == 1]
    else:
        definition = "risk_band HIGH/CRITICAL proxy (no ground-truth labels available)"
        fraud_txns = [t for t in txns if t.risk_band in ("HIGH", "CRITICAL")]

    fraud_value = sum(t.amount or 0 for t in fraud_txns)
    fraud_count = len(fraud_txns)
    fraud_ids = {t.id for t in fraud_txns}

    detected_fraud = [t for t in fraud_txns if t.risk_band in ("HIGH", "CRITICAL")]
    missed_fraud = [t for t in fraud_txns if t.risk_band not in ("HIGH", "CRITICAL")]
    blocked_legit = [t for t in txns if t.risk_band in ("HIGH", "CRITICAL") and t.id not in fraud_ids] if has_labels else []

    detected_fraud_value = sum(t.amount or 0 for t in detected_fraud)
    missed_fraud_value = sum(t.amount or 0 for t in missed_fraud)
    blocked_legit_value = sum(t.amount or 0 for t in blocked_legit)

    open_reviews = db.query(ReviewCase).filter(ReviewCase.dataset_id == dataset_id, ReviewCase.status == "open").count()
    high_risk_count = db.query(Transaction).filter(
        Transaction.dataset_id == dataset_id, Transaction.risk_band.in_(["HIGH", "CRITICAL"])
    ).count()

    return {
        "definition_used": definition,
        "total_transaction_value": round(total_value, 2),
        "total_transactions": total_count,
        "potential_fraud_exposure": round(fraud_value, 2),
        "fraud_count": fraud_count,
        "fraud_rate": round(fraud_count / total_count, 4) if total_count else 0.0,
        "detected_fraud_value": round(detected_fraud_value, 2),
        "missed_fraud_value": round(missed_fraud_value, 2),
        "blocked_legitimate_value": round(blocked_legit_value, 2),
        "estimated_prevented_loss": round(detected_fraud_value, 2),
        "open_review_cases": open_reviews,
        "high_risk_transaction_count": high_risk_count,
    }


# ---- simple on-disk raw dataframe cache (keeps API stateless-ish without needing a blob store) ----
import os
CACHE_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "_dataset_cache")
os.makedirs(CACHE_DIR, exist_ok=True)


def _cache_raw_df(dataset_id: str, df: pd.DataFrame):
    df.to_parquet(os.path.join(CACHE_DIR, f"{dataset_id}.parquet"))


def _load_raw_df(dataset_id: str) -> pd.DataFrame:
    path = os.path.join(CACHE_DIR, f"{dataset_id}.parquet")
    if not os.path.exists(path):
        raise HTTPException(404, "Raw dataset cache not found; please re-upload.")
    return pd.read_parquet(path)
