"""Churn prediction tool.

    predict_churn(features: dict) -> {"status": "ok" | "error", "data": ..., "message": ...}

It never raises an exception: problems come back as status "error".
Extra fields (for example MonthlyCharges or TotalCharges) are accepted and ignored.
"""

import json
from pathlib import Path

import joblib
import pandas as pd

MODELS_DIR = Path(__file__).resolve().parent.parent / "models"
MODEL = joblib.load(MODELS_DIR / "churn_model.joblib")
FIELDS = json.loads((MODELS_DIR / "feature_schema.json").read_text(encoding="utf-8"))["features"]
# decision threshold tuned on the training data by train_model.py
THRESHOLD = json.loads((MODELS_DIR / "metrics.json").read_text(encoding="utf-8"))["threshold"]


def result(status, data, message):
    return {"status": status, "data": data, "message": message}


def validate(features):
    """Return (row, None) if the input is valid, otherwise (None, error_result)."""
    missing = [f["name"] for f in FIELDS if features.get(f["name"]) is None]
    if missing:
        return None, result("error", {"missing_fields": missing},
                            "Please provide these customer fields: " + ", ".join(missing) + ".")
    row = {}
    for f in FIELDS:
        name, value = f["name"], features[f["name"]]
        if f["type"] == "numeric":
            try:
                value = float(value)
            except (TypeError, ValueError):
                return None, result("error", {"invalid_field": name}, f"'{name}' must be a number.")
            if value < 0:
                return None, result("error", {"invalid_field": name}, f"'{name}' must be >= 0.")
        else:
            # compare as text so that SeniorCitizen works with 1 or "1"
            matches = [a for a in f["allowed_values"] if str(a) == str(value)]
            if not matches:
                return None, result("error", {"invalid_field": name, "allowed_values": f["allowed_values"]},
                                    f"'{name}' must be one of {f['allowed_values']}.")
            value = matches[0]
        row[name] = value
    return row, None


def top_factors(df, row, n=3):
    """The n features that pushed this prediction the most.
    For logistic regression: contribution = coefficient x (scaled / one-hot) value."""
    prep, model = MODEL.named_steps["prep"], MODEL.named_steps["model"]
    x = prep.transform(df)
    x = x.toarray()[0] if hasattr(x, "toarray") else x[0]
    contributions = model.coef_[0] * x

    # each one-hot column belongs to one original feature, e.g. "Contract_Two year" -> Contract
    owners = list(prep.transformers_[0][2])  # numeric columns
    encoder, cat_cols = prep.transformers_[1][1], prep.transformers_[1][2]
    for col, cats in zip(cat_cols, encoder.categories_):
        owners += [col] * len(cats)

    totals = {}
    for name, c in zip(owners, contributions):
        totals[name] = totals.get(name, 0) + float(c)
    top = sorted(totals.items(), key=lambda kv: abs(kv[1]), reverse=True)[:n]
    return [{"feature": name, "value": row[name],
             "effect": "increases_risk" if w > 0 else "decreases_risk", "weight": round(w, 4)}
            for name, w in top]


def predict_churn(features):
    try:
        if not isinstance(features, dict):
            return result("error", None, "features must be a dictionary.")
        row, error = validate(features)
        if error:
            return error

        df = pd.DataFrame([row])
        p = float(MODEL.predict_proba(df)[0, 1])
        # risk levels follow the team's shared retention policy (separate from the label threshold)
        risk = "low" if p < 0.4 else "medium" if p < 0.7 else "high"
        data = {"probability": round(p, 4),
                "label": "churn" if p >= THRESHOLD else "no_churn",
                "threshold": THRESHOLD,
                "risk_level": risk,
                "top_factors": top_factors(df, row)}
        return result("ok", data, f"Churn probability {p:.1%} ({risk} risk).")
    except Exception as e:  # never raise, return the error instead
        return result("error", None, f"Prediction failed: {e}")


if __name__ == "__main__":
    example = {
        "gender": "Female", "SeniorCitizen": 0, "Partner": "No", "Dependents": "No",
        "tenure": 2, "PhoneService": "Yes", "MultipleLines": "No",
        "InternetService": "Fiber optic", "OnlineSecurity": "No", "OnlineBackup": "No",
        "DeviceProtection": "No", "TechSupport": "No", "StreamingTV": "Yes",
        "StreamingMovies": "Yes", "Contract": "Month-to-month", "PaperlessBilling": "Yes",
        "PaymentMethod": "Electronic check",
    }
    print(json.dumps(predict_churn(example), indent=2))
    print(json.dumps(predict_churn({"tenure": 5}), indent=2))
