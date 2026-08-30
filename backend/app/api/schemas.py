from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict


class GenerateDatasetRequest(BaseModel):
    num_records: int = 5000
    fraud_rate: float = 0.03
    num_clusters: int = 3
    cluster_severity: str = "medium"
    days: int = 30
    num_customers: int = 800
    num_merchants: int = 40
    seed: Optional[int] = None
    inject_recent_burst: bool = False
    recent_burst_hours: int = 12


class AnalyzeRequest(BaseModel):
    overrides: Optional[dict] = None
    clean_strategy: str = "exclude_invalid"
    risk_threshold: float = 0.5


class ReviewActionRequest(BaseModel):
    reason: Optional[str] = None
    analyst: Optional[str] = "analyst"


class InvestigatorQueryRequest(BaseModel):
    question: str


class DatasetOut(BaseModel):
    id: str
    filename: str
    file_type: str
    uploaded_at: datetime
    status: str
    num_records: int
    analysis_mode: Optional[str]
    unavailable_fields: Optional[list] = None
    error_message: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)
