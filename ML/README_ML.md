# Customer Churn Prediction (ML part)

Machine-learning part of the *Customer Churn Retention Agent* project (Introduction to Data Science).
It predicts whether a telecom customer is likely to leave (**churn**) and explains why.
The agent uses one function: `predict_churn(features)`.

- **Dataset:** [IBM Telco Customer Churn](https://github.com/IBM/telco-customer-churn-on-icp4d), with 7,043 customers and 21 columns (`data/`).
- **Model:** Logistic Regression inside a scikit-learn Pipeline (scaling + one-hot encoding + model), saved to `models/churn_model.joblib`.

## Folder structure

```
ML/
├── data/Telco-Customer-Churn.csv   raw dataset
├── notebooks/eda.ipynb             short exploration (already run)
├── src/
│   ├── data_prep.py                load + clean the data, write the feature schema
│   ├── train_model.py              compare 3 models, save the best one + metrics + plots
│   └── ml_tool.py                  predict_churn(features)
├── models/                         saved model, feature_schema.json, metrics.json, 2 plots
├── tests/test_ml_tool.py
└── requirements.txt
```

## Setup

**Windows (PowerShell)**
```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

**Mac / Linux**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run

From the `ML` folder (`cd ML`):

```bash
python src/data_prep.py      # clean data, write models/feature_schema.json
python src/train_model.py    # train + compare models, save models/*
python -m pytest             # run the tests (7 tests)
python src/ml_tool.py        # example predictions
```

The trained model is already in `models/`, so you can call `predict_churn` without retraining.

## How to use `predict_churn`

```python
from src.ml_tool import predict_churn

result = predict_churn({
    "gender": "Female", "SeniorCitizen": 0, "Partner": "No", "Dependents": "No",
    "tenure": 2, "PhoneService": "Yes", "MultipleLines": "No",
    "InternetService": "Fiber optic", "OnlineSecurity": "No", "OnlineBackup": "No",
    "DeviceProtection": "No", "TechSupport": "No", "StreamingTV": "Yes",
    "StreamingMovies": "Yes", "Contract": "Month-to-month", "PaperlessBilling": "Yes",
    "PaymentMethod": "Electronic check",
})
```

It always returns `{"status", "data", "message"}` and never raises an exception.

**Success**
```json
{
  "status": "ok",
  "data": {
    "probability": 0.9133,
    "label": "churn",
    "threshold": 0.55,
    "risk_level": "high",
    "top_factors": [
      {"feature": "tenure", "value": 2.0, "effect": "increases_risk", "weight": 0.9375},
      {"feature": "Contract", "value": "Month-to-month", "effect": "increases_risk", "weight": 0.6697},
      {"feature": "InternetService", "value": "Fiber optic", "effect": "increases_risk", "weight": 0.4587}
    ]
  },
  "message": "Churn probability 91.3% (high risk)."
}
```

- `label`: `"churn"` if probability ≥ `threshold`, otherwise `"no_churn"`. The threshold (0.55) was tuned on the training data, see [Results](#results).
- `risk_level`: `low` (< 0.4), `medium` (0.4–0.7), `high` (≥ 0.7). These cut-offs follow the team's shared
  retention policy (`offers.json`). They are separate from the label `threshold`, so a customer at 0.6 is
  labelled `churn` with `medium` risk.
- `top_factors`: the 3 features that pushed this prediction the most (coefficient × value).

**Error: missing fields** (the agent should ask the user for them)
```json
{"status": "error", "data": {"missing_fields": ["gender", "Partner", "..."]},
 "message": "Please provide these customer fields: gender, Partner, ..."}
```
A wrong category or a negative or non-numeric number also returns `status: "error"`, with `data.invalid_field`.

### Input fields (all 17 are required)

| Field | Type | Allowed values |
|---|---|---|
| `gender` | categorical | Female, Male |
| `SeniorCitizen` | categorical | 0, 1 |
| `Partner`, `Dependents`, `PhoneService`, `PaperlessBilling` | categorical | No, Yes |
| `MultipleLines` | categorical | No, No phone service, Yes |
| `InternetService` | categorical | DSL, Fiber optic, No |
| `OnlineSecurity`, `OnlineBackup`, `DeviceProtection`, `TechSupport`, `StreamingTV`, `StreamingMovies` | categorical | No, No internet service, Yes |
| `Contract` | categorical | Month-to-month, One year, Two year |
| `PaymentMethod` | categorical | Bank transfer (automatic), Credit card (automatic), Electronic check, Mailed check |
| `tenure` | numeric (months) | ≥ 0 (data: 0–72) |

The same list is saved in `models/feature_schema.json`.
`MonthlyCharges` and `TotalCharges` are **not** model inputs (see below). If they are sent, they are ignored.

## Data cleaning

- `TotalCharges` is read as text because 11 cells contain a blank space. All 11 customers have
  `tenure = 0` (new, not billed yet), so they are set to **0**. See `notebooks/eda.ipynb`.
- `Churn` is mapped Yes → 1, No → 0. `customerID` is dropped because it is not a feature.

## Removed redundant features

Two columns repeat information the model already has:

| Column | Why it is redundant |
|---|---|
| `TotalCharges` | ≈ `tenure` × `MonthlyCharges` (correlation **0.9996**) |
| `MonthlyCharges` | ≈ the price of the services the customer has: the service columns explain **99.9%** of it (R² = 0.9988) |

With them in the model, the coefficients split the same information between columns. So the explanations
showed confusing signs: for example, a high monthly bill was marked `decreases_risk`.
After removing them, ROC-AUC barely changed (0.842 → 0.839), and every top factor makes sense.

## Results

The data is split 80/20 with stratification (`random_state=42`): 5,634 customers for training, 1,409 for testing.
CV ROC-AUC is the 5-fold mean on the training set. All other columns are on the test set.

**1. Model comparison** (threshold 0.5)

| Model | CV ROC-AUC | Accuracy | Precision | Recall | F1 | ROC-AUC |
|---|---|---|---|---|---|---|
| **Logistic Regression** | **0.845** | 0.742 | 0.509 | **0.778** | **0.615** | **0.839** |
| Random Forest | 0.808 | 0.750 | 0.523 | 0.631 | 0.572 | 0.808 |
| XGBoost | 0.815 | 0.747 | 0.517 | 0.685 | 0.589 | 0.819 |

**Why Logistic Regression:**
- It has the best ROC-AUC, recall and F1.
- For retention, missing a customer who leaves costs more than contacting one who would stay, so **recall** matters most.
- It is easy to explain: `top_factors` comes straight from its coefficients.

**2. Threshold tuning**

The threshold is the probability above which we say "churn". It is chosen on the **training data only**:
- `cross_val_predict` (5-fold) gives an out-of-fold probability for every training customer.
- We try thresholds from 0.30 to 0.70 and keep the one with the best F1, which is **0.55**.
- The test set is not used, so the test numbers stay honest.

| Logistic Regression | Accuracy | Precision | Recall | F1 | ROC-AUC |
|---|---|---|---|---|---|
| threshold 0.5 | 0.742 | 0.509 | 0.778 | 0.615 | 0.839 |
| **threshold 0.55 (used)** | **0.752** | **0.524** | 0.743 | 0.614 | 0.839 |

There are fewer false alarms (253 instead of 281) and accuracy goes up, but the model catches a few fewer churners (278 of 374 instead of 291).
Precision cannot go much higher without losing many churners: that is the trade-off in this data.

Accuracy is lower than you might expect on purpose. `class_weight="balanced"` makes the model focus on churners.
A model that always says "no churn" would already get 73.5% accuracy while catching no churners.

Plots: `models/confusion_matrix.png` (at threshold 0.55) and `models/roc_curves.png`. All numbers are in `models/metrics.json`.

## Limitations

- About 1 in 2 "churn" alerts is still a false alarm (precision 0.52). For retention this is acceptable,
  because contacting a customer who would stay costs little. A different business cost could justify another threshold.
- The `weight` in `top_factors` explains this model's decision. It does not prove what causes churn.
- Public sample data from one US telecom, not our real customers.
