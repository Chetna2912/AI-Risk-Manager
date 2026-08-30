from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.db.models import InvestigatorQuery
from app.ml.investigator import run_investigator_query
from app.api.schemas import InvestigatorQueryRequest
from app.core.audit import log_event

router = APIRouter(prefix="/api/investigator", tags=["investigator"])


@router.post("/query")
def investigator_query(req: InvestigatorQueryRequest, dataset_id: str = Query(...), db: Session = Depends(get_db)):
    result = run_investigator_query(db, dataset_id, req.question)

    record = InvestigatorQuery(
        dataset_id=dataset_id, question=req.question, answer=result["answer"],
        tool_calls=result.get("tool_calls"),
    )
    db.add(record)
    db.commit()

    log_event(db, "AI_EXPLANATION_GENERATED", entity_id=record.id, dataset_id=dataset_id,
              reason=req.question[:200])

    return result
