"""Churn prediction service (GitOps demo).

    uvicorn src.app.main:app --port 8000

/health   which model is running (Lab 1 Twist 3, Lab 3 lineage)
/predict  a churn probability for one customer (Lab 2)
/metrics  Prometheus metrics: requests, latency, errors, predictions (Lab 5)

FAULT_INJECTION_RATE (default 0) makes that share of /predict calls fail with 500. It is how we
rehearse an incident on purpose: a release sets it above zero, the availability SLO burns, the
alert fires, and `git revert` takes it away again. Nothing injects faults unless the manifest asks.
"""

import json
import os
import random
import time
from pathlib import Path
from typing import Literal

import joblib
import pandas as pd
from fastapi import FastAPI, HTTPException, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from pydantic import BaseModel, Field

from src import schema

MODEL_DIR = Path(os.getenv("MODEL_DIR", "models"))
FAULT_INJECTION_RATE = max(0.0, min(1.0, float(os.getenv("FAULT_INJECTION_RATE", "0"))))
model = joblib.load(MODEL_DIR / "model.joblib")
meta = json.loads((MODEL_DIR / "metadata.json").read_text())

app = FastAPI(title="AI381 churn API (starter)", version=meta["model_version"])

REQUESTS = Counter("http_requests_total", "HTTP requests", ["path", "status"])
LATENCY = Histogram(
    "http_request_duration_seconds",
    "Request latency",
    ["path"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5),
)
PREDICTIONS = Histogram(
    "churn_prediction_probability",
    "Predicted churn probability",
    buckets=(0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0),
)
# One flat series whose labels say which build is answering. During a rollout the dashboard shows
# two values at once, so you can watch the old version drain and the new one take over.
BUILD = Gauge("churn_app_info", "Which build is serving", ["model_version", "fault_injection_rate"])
BUILD.labels(meta["model_version"], f"{FAULT_INJECTION_RATE:g}").set(1)


class Customer(BaseModel):
    tenure_months: int = Field(ge=0, le=120)
    monthly_charges: float = Field(gt=0, le=1000)
    contract: Literal["month-to-month", "one-year", "two-year"]
    internet_service: Literal["dsl", "fiber", "none"]
    support_calls: int = Field(ge=0, le=50)


@app.middleware("http")
async def observe(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    path = request.url.path
    if path != "/metrics":
        LATENCY.labels(path).observe(time.perf_counter() - start)
        REQUESTS.labels(path, str(response.status_code)).inc()
    return response


@app.get("/health")
def health():
    """Which model is running, trained on which data, from which commit."""
    return {"status": "ok", **meta, "fault_injection_rate": FAULT_INJECTION_RATE}


@app.post("/predict")
def predict(customer: Customer):
    if FAULT_INJECTION_RATE and random.random() < FAULT_INJECTION_RATE:
        raise HTTPException(status_code=500, detail="injected fault: FAULT_INJECTION_RATE is set")
    X = pd.DataFrame([customer.model_dump()])[schema.FEATURES]
    p = float(model.predict_proba(X)[0, 1])  # column 1 = probability of churn
    PREDICTIONS.observe(p)
    return {"churn_probability": round(p, 3), "model_version": meta["model_version"]}


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
# release for the video
# release for the video
