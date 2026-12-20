from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.db.session import init_db
from app.api import datasets, transactions, spikes_clusters, review, model_audit, investigator, events


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="AI Risk Sentinel", version="1.0.0",
              description="Explainable, cost-sensitive merchant fraud and risk intelligence platform",
              lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    return {"status": "ok"}


app.include_router(datasets.router)
app.include_router(transactions.router)
app.include_router(spikes_clusters.router)
app.include_router(review.router)
app.include_router(model_audit.router)
app.include_router(investigator.router)
app.include_router(events.router)

STATIC_DIR = Path(__file__).resolve().parents[1] / "static"

if STATIC_DIR.is_dir():
    app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str):
        return FileResponse(STATIC_DIR / "index.html")
