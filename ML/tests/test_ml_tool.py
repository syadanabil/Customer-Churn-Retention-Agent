"""Tests for predict_churn. Run from the ML folder:  python -m pytest"""

from src.ml_tool import predict_churn

CUSTOMER = {
    "gender": "Female", "SeniorCitizen": 0, "Partner": "No", "Dependents": "No",
    "tenure": 2, "PhoneService": "Yes", "MultipleLines": "No",
    "InternetService": "Fiber optic", "OnlineSecurity": "No", "OnlineBackup": "No",
    "DeviceProtection": "No", "TechSupport": "No", "StreamingTV": "Yes",
    "StreamingMovies": "Yes", "Contract": "Month-to-month", "PaperlessBilling": "Yes",
    "PaymentMethod": "Electronic check",
}


def test_high_risk_customer():
    res = predict_churn(CUSTOMER)
    assert res["status"] == "ok"
    assert res["data"]["label"] == "churn"
    assert res["data"]["risk_level"] == "high"


def test_low_risk_customer():
    loyal = {**CUSTOMER, "tenure": 60, "Contract": "Two year", "InternetService": "DSL",
             "PaymentMethod": "Bank transfer (automatic)"}
    res = predict_churn(loyal)
    assert res["data"]["label"] == "no_churn"
    assert res["data"]["risk_level"] == "low"  # probability < 0.4


def test_output_format():
    res = predict_churn(CUSTOMER)
    assert set(res) == {"status", "data", "message"}
    assert set(res["data"]) == {"probability", "label", "threshold", "risk_level", "top_factors"}
    assert 0 <= res["data"]["probability"] <= 1
    assert 0.3 <= res["data"]["threshold"] <= 0.7
    assert len(res["data"]["top_factors"]) == 3


def test_extra_fields_are_ignored():
    # MonthlyCharges / TotalCharges are not model features: sending them changes nothing
    extra = {**CUSTOMER, "MonthlyCharges": 95.5, "TotalCharges": 191.0}
    assert predict_churn(extra)["data"] == predict_churn(CUSTOMER)["data"]


def test_missing_fields():
    res = predict_churn({"tenure": 5, "Contract": "Month-to-month"})
    assert res["status"] == "error"
    assert "InternetService" in res["data"]["missing_fields"]


def test_wrong_category():
    res = predict_churn({**CUSTOMER, "Contract": "Three year"})
    assert res["status"] == "error"
    assert res["data"]["invalid_field"] == "Contract"


def test_bad_numbers():
    assert predict_churn({**CUSTOMER, "tenure": -10})["status"] == "error"
    assert predict_churn({**CUSTOMER, "tenure": "abc"})["status"] == "error"
