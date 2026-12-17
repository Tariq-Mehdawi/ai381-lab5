"""Evidently drift report for the churn service.

    python -m drift.drift_report

Reference = the data the model was trained on (data/churn_v1.csv).
Current   = 500 requests the service would receive after a deliberate shift in the customer mix:
            shorter tenures, higher prices, more month-to-month contracts. That is the shape of a
            real change — a promotion aimed at new customers — rather than random noise.

The model's own output is scored on both sides and included as a column, so the report answers the
question that actually matters: not only "has the input changed?" but "has the change moved what
the model says?". Input drift that moves nothing is often fine; prediction drift is what reaches
the business.

Writes reports/drift_report.html (the deliverable), reports/drift_summary.json (the numbers, for
anything that wants to read them) and a markdown table on stdout.
"""

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from evidently import Report
from evidently.presets import DataDriftPreset

from src import schema

FEATURES = schema.FEATURES
REFERENCE_FILE = "data/churn_v1.csv"
N_REQUESTS = 500
SEED = 7


def shifted_requests(ref: pd.DataFrame, n: int = N_REQUESTS, seed: int = SEED) -> pd.DataFrame:
    """The customer mix after a campaign aimed at new, premium, no-commitment customers."""
    rng = np.random.default_rng(seed)
    cur = ref.sample(n, replace=True, random_state=seed).reset_index(drop=True)
    cur["tenure_months"] = (cur["tenure_months"] * 0.4).round().astype(int)                  # newer customers
    cur["monthly_charges"] = (cur["monthly_charges"] * 1.25 + rng.normal(0, 5, n)).round(2)  # higher prices
    cur.loc[rng.random(n) < 0.3, "contract"] = "month-to-month"                              # fewer commitments
    return cur


def load_model():
    """Use the packaged model if there is one; otherwise train the same pipeline the image trains."""
    for path in (Path("models/model.joblib"), Path("artifacts/model.joblib")):
        if path.exists():
            return joblib.load(path)
    from src.train import train as trainer

    trainer.train()
    return joblib.load("models/model.joblib")


def main() -> dict:
    model = load_model()
    ref = pd.read_csv(REFERENCE_FILE)[FEATURES]
    cur = shifted_requests(ref)

    # The prediction is a column like any other, so Evidently tests it for drift too.
    ref = ref.assign(churn_probability=model.predict_proba(ref[FEATURES])[:, 1])
    cur = cur.assign(churn_probability=model.predict_proba(cur[FEATURES])[:, 1])

    snapshot = Report([DataDriftPreset()]).run(reference_data=ref, current_data=cur)

    Path("reports").mkdir(exist_ok=True)
    snapshot.save_html("reports/drift_report.html")

    results = snapshot.dict()["metrics"]
    summary = {
        "reference": {"file": REFERENCE_FILE, "rows": len(ref)},
        "current": {"description": "500 requests after a shift to newer, pricier, month-to-month customers",
                    "rows": len(cur), "seed": SEED},
        "mean_prediction": {"reference": round(float(ref["churn_probability"].mean()), 4),
                            "current": round(float(cur["churn_probability"].mean()), 4)},
        "columns": {},
    }
    for m in results:
        name = m["metric_name"]
        if name.startswith("DriftedColumnsCount"):
            summary["drifted_columns"] = int(m["value"]["count"])
            summary["drifted_share"] = round(float(m["value"]["share"]), 3)
        elif name.startswith("ValueDrift"):
            column = name.split("column=")[1].split(",")[0]
            method = name.split("method=")[1].split(",")[0]
            threshold = float(name.split("threshold=")[1].rstrip(")"))
            score = float(m["value"])
            summary["columns"][column] = {"method": method, "score": round(score, 4),
                                          "threshold": threshold, "drifted": score > threshold}

    Path("reports/drift_summary.json").write_text(json.dumps(summary, indent=2) + "\n")

    print(f"| {'column':<20} | {'test':<32} | {'score':>8} | {'threshold':>9} | drift |")
    print(f"|{'-' * 22}|{'-' * 34}|{'-' * 10}|{'-' * 11}|-------|")
    for column, r in summary["columns"].items():
        print(f"| {column:<20} | {r['method']:<32} | {r['score']:>8.4f} | {r['threshold']:>9.2f} | "
              f"{'YES' if r['drifted'] else 'no':<5} |")
    print(f"\n{summary['drifted_columns']} of {len(summary['columns'])} columns drifted.")
    print(f"Mean predicted churn: {summary['mean_prediction']['reference']:.3f} (reference) -> "
          f"{summary['mean_prediction']['current']:.3f} (current)")
    print("\nsaved reports/drift_report.html and reports/drift_summary.json")
    return summary


if __name__ == "__main__":
    main()
