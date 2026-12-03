"""Train and compare 3 classifiers, save the best one and tune its decision threshold.

Run:  python src/train_model.py   (after data_prep.py)

Saves to models/: churn_model.joblib (preprocessing + model in one Pipeline),
metrics.json, confusion_matrix.png, roc_curves.png
"""

import json
from datetime import date

import joblib
import matplotlib
matplotlib.use("Agg")  # save plots to files, no window
import matplotlib.pyplot as plt
import numpy as np
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (ConfusionMatrixDisplay, RocCurveDisplay, accuracy_score,
                             f1_score, precision_score, recall_score, roc_auc_score)
from sklearn.model_selection import (cross_val_predict, cross_val_score, StratifiedKFold,
                                     train_test_split)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from xgboost import XGBClassifier

from data_prep import NUMERIC, ROOT, SCHEMA_JSON, TARGET, load_and_clean

MODELS_DIR = ROOT / "models"

# 1. Data and a stratified 80/20 split (same churn rate in train and test)
df = load_and_clean()
schema = json.loads(SCHEMA_JSON.read_text(encoding="utf-8"))
features = [f["name"] for f in schema["features"]]
categorical = [f for f in features if f not in NUMERIC]

X, y = df[features], df[TARGET]
X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, stratify=y, random_state=42)

# 2. Preprocessing: scale numbers, one-hot encode categories
preprocess = ColumnTransformer([
    ("num", StandardScaler(), NUMERIC),
    ("cat", OneHotEncoder(handle_unknown="ignore"), categorical),
])

# 3. Three models. The data is imbalanced (26.5% churn), so each one gives more weight to churners.
neg, pos = (y_train == 0).sum(), (y_train == 1).sum()
models = {
    "LogisticRegression": LogisticRegression(class_weight="balanced", max_iter=1000),
    "RandomForest": RandomForestClassifier(class_weight="balanced", random_state=42),
    "XGBoost": XGBClassifier(scale_pos_weight=neg / pos, random_state=42),
}

# 4. 5-fold cross-validation on train, then evaluate on the test set
cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
results, pipelines, probas = {}, {}, {}
for name, model in models.items():
    pipe = Pipeline([("prep", preprocess), ("model", model)])
    cv_auc = float(cross_val_score(pipe, X_train, y_train, cv=cv, scoring="roc_auc").mean())
    pipe.fit(X_train, y_train)
    proba = pipe.predict_proba(X_test)[:, 1]
    pred = (proba >= 0.5).astype(int)
    results[name] = {
        "cv_roc_auc": round(cv_auc, 4),
        "accuracy": round(accuracy_score(y_test, pred), 4),
        "precision": round(precision_score(y_test, pred), 4),
        "recall": round(recall_score(y_test, pred), 4),
        "f1": round(f1_score(y_test, pred), 4),
        "roc_auc": round(roc_auc_score(y_test, proba), 4),
    }
    pipelines[name], probas[name] = pipe, proba
    print(name, results[name])

# 5. Best model = highest test ROC-AUC
best = max(results, key=lambda n: results[n]["roc_auc"])
print("Best model:", best)

# 6. Tune the decision threshold on the TRAINING data only (the test set stays unseen):
#    out-of-fold probabilities from 5-fold CV, then pick the threshold with the best F1.
oof = cross_val_predict(pipelines[best], X_train, y_train, cv=cv, method="predict_proba")[:, 1]
candidates = np.round(np.arange(0.30, 0.701, 0.01), 2)
threshold = float(max(candidates, key=lambda t: f1_score(y_train, oof >= t)))

proba = probas[best]
pred = (proba >= threshold).astype(int)
tuned = {
    "threshold": threshold,
    "accuracy": round(accuracy_score(y_test, pred), 4),
    "precision": round(precision_score(y_test, pred), 4),
    "recall": round(recall_score(y_test, pred), 4),
    "f1": round(f1_score(y_test, pred), 4),
    "roc_auc": results[best]["roc_auc"],
}
print("Tuned threshold:", tuned)

joblib.dump(pipelines[best], MODELS_DIR / "churn_model.joblib")
metrics = {"best_model": best, "threshold": threshold, "models_at_0.5": results,
           "best_model_at_threshold": tuned,
           "train_size": len(X_train), "test_size": len(X_test),
           "sklearn_version": sklearn.__version__, "trained_on": str(date.today())}
(MODELS_DIR / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")

# 7. Plots
ConfusionMatrixDisplay.from_predictions(y_test, pred,
                                        display_labels=["Stay", "Churn"], cmap="Blues", colorbar=False)
plt.title(f"{best} - confusion matrix (threshold {threshold})")
plt.savefig(MODELS_DIR / "confusion_matrix.png", dpi=150, bbox_inches="tight")
plt.close()

fig, ax = plt.subplots()
for name, proba in probas.items():
    RocCurveDisplay.from_predictions(y_test, proba, name=name, ax=ax)
ax.plot([0, 1], [0, 1], "--", color="grey")
ax.set_title("ROC curves (test set)")
fig.savefig(MODELS_DIR / "roc_curves.png", dpi=150, bbox_inches="tight")
print("Saved model, metrics and plots to", MODELS_DIR)
