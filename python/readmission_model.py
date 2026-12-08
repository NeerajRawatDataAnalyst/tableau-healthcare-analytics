"""30-day readmission risk model: logistic regression (scikit-learn) on vw_readmission_features.

Time-based split (no shuffling across time): train on index discharges before TEST_START, evaluate
on later index discharges. Features are limited to what is known at discharge.
"""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score, roc_curve
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

NUMERIC = ["age_at_admit", "chronic_conditions", "los_days", "los_oe", "prior_ip_12m", "ed_visits_6m"]
CATEGORICAL = ["drg_group_id", "discharge_disposition", "admit_source", "payer_type"]
TEST_START = date(2025, 7, 1)


def load_features(con) -> pd.DataFrame:
    df = con.execute("SELECT * FROM vw_readmission_features").df()
    df["discharge_date"] = pd.to_datetime(df["discharge_date"]).dt.date
    return df


def make_pipeline() -> Pipeline:
    pre = ColumnTransformer([
        ("num", StandardScaler(), NUMERIC),
        ("cat", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL),
    ])
    return Pipeline([("pre", pre), ("clf", LogisticRegression(max_iter=2000, C=1.0))])


def train_and_evaluate(df: pd.DataFrame, test_start: date = TEST_START) -> dict:
    train = df[df.discharge_date < test_start]
    test = df[df.discharge_date >= test_start]
    model = make_pipeline().fit(train[NUMERIC + CATEGORICAL], train["readmit_30d"])
    p_train = model.predict_proba(train[NUMERIC + CATEGORICAL])[:, 1]
    p_test = model.predict_proba(test[NUMERIC + CATEGORICAL])[:, 1]
    y = test["readmit_30d"].to_numpy()
    # decile lift on the held-out set
    order = np.argsort(-p_test)
    deciles = np.array_split(order, 10)
    dec = [{"decile": i + 1, "n": int(len(ix)), "mean_predicted": float(p_test[ix].mean()),
            "observed_rate": float(y[ix].mean())} for i, ix in enumerate(deciles)]
    fpr, tpr, _ = roc_curve(y, p_test)
    grid = np.linspace(0, 1, 41)
    roc = [[float(x), float(np.interp(x, fpr, tpr))] for x in grid]
    names = model.named_steps["pre"].get_feature_names_out()
    coefs = model.named_steps["clf"].coef_[0]
    top = sorted(zip(names, coefs), key=lambda t: -abs(t[1]))[:8]
    return {
        "model": "LogisticRegression (scikit-learn), standardised numerics + one-hot categoricals",
        "split": f"train: index discharges < {test_start}; test: >= {test_start} (time-based hold-out)",
        "train_rows": int(len(train)), "test_rows": int(len(test)),
        "train_base_rate": float(train["readmit_30d"].mean()), "test_base_rate": float(y.mean()),
        "auc_train": float(roc_auc_score(train["readmit_30d"], p_train)),
        "auc_test": float(roc_auc_score(y, p_test)),
        "brier_test": float(brier_score_loss(y, p_test)),
        "top_decile_rate": dec[0]["observed_rate"], "top_decile_lift": dec[0]["observed_rate"] / float(y.mean()),
        "deciles": dec, "roc_curve": roc,
        "top_coefficients": [[str(n), round(float(c), 3)] for n, c in top],
    }


if __name__ == "__main__":
    import json
    import pipeline
    con = pipeline.build()
    res = train_and_evaluate(load_features(con))
    print(json.dumps({k: v for k, v in res.items() if k not in ("deciles", "roc_curve")}, indent=2))
