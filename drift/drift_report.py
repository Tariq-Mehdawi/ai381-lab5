# drift/drift_report.py
from pathlib import Path

import numpy as np
import pandas as pd
from evidently import Report
from evidently.presets import DataDriftPreset

FEATURES = ["tenure_months", "monthly_charges", "contract", "internet_service", "support_calls"]


def shifted_requests(ref: pd.DataFrame, n: int = 500, seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    cur = ref.sample(n, replace=True, random_state=seed).reset_index(drop=True)
    cur["tenure_months"] = (cur["tenure_months"] * 0.4).round().astype(int)               # newer customers
    cur["monthly_charges"] = (cur["monthly_charges"] * 1.25 + rng.normal(0, 5, n)).round(2)  # higher prices
    cur.loc[rng.random(n) < 0.3, "contract"] = "month-to-month"                           # fewer long contracts
    return cur


ref = pd.read_csv("data/churn_v1.csv")[FEATURES]
snapshot = Report([DataDriftPreset()]).run(reference_data=ref, current_data=shifted_requests(ref))
Path("reports").mkdir(exist_ok=True)
snapshot.save_html("reports/drift_report.html")
print("saved reports/drift_report.html")
