"""Load and clean the IBM Telco Customer Churn data.

Run:  python src/data_prep.py
It prints a short summary and writes models/feature_schema.json
(the 17 input fields the model expects, shared with the rest of the team).
"""

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA_CSV = ROOT / "data" / "Telco-Customer-Churn.csv"
SCHEMA_JSON = ROOT / "models" / "feature_schema.json"

TARGET = "Churn"
NUMERIC = ["tenure"]

# Columns NOT used as features, because they repeat information the model already has:
#   TotalCharges   ~= tenure x MonthlyCharges                 (correlation 0.9996)
#   MonthlyCharges ~= the price of the services the customer has  (R^2 = 0.9988 from the service columns)
# With them, the explanations (top_factors) showed confusing signs, and ROC-AUC was the same.
REDUNDANT = ["TotalCharges", "MonthlyCharges"]


def load_and_clean(path=DATA_CSV):
    df = pd.read_csv(path)

    # TotalCharges is read as text because 11 rows contain a blank " ".
    # All 11 are new customers (tenure = 0) who have not paid yet, so 0 is the correct value.
    df["TotalCharges"] = pd.to_numeric(df["TotalCharges"], errors="coerce").fillna(0.0)

    # Target: Yes -> 1, No -> 0
    df[TARGET] = df[TARGET].map({"Yes": 1, "No": 0})

    # customerID is only an identifier, not a feature
    return df.drop(columns=["customerID"])


def build_schema(df):
    """Describe every feature: numeric (min/max) or categorical (allowed values)."""
    features = []
    for col in df.columns.drop([TARGET] + REDUNDANT):
        if col in NUMERIC:
            features.append({"name": col, "type": "numeric",
                             "min": float(df[col].min()), "max": float(df[col].max())})
        else:
            # SeniorCitizen is stored as 0/1 but it is a yes/no flag, so it is categorical
            values = sorted(df[col].unique().tolist())
            features.append({"name": col, "type": "categorical", "allowed_values": values})
    return {"target": TARGET, "features": features}


if __name__ == "__main__":
    df = load_and_clean()
    print("Shape:", df.shape)
    print("Churn rate:", round(df[TARGET].mean(), 4))
    print("Missing values:", int(df.isna().sum().sum()))

    SCHEMA_JSON.parent.mkdir(exist_ok=True)
    SCHEMA_JSON.write_text(json.dumps(build_schema(df), indent=2), encoding="utf-8")
    print("Saved", SCHEMA_JSON)
