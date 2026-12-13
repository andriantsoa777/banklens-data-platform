"""Surveillance des modèles en production : dérive des données (PSI) entre la période d'entraînement et
le dernier mois. Une dérive n'est pas une panne : c'est un signal pour réentraîner ou réexaminer le modèle."""
from __future__ import annotations

import numpy as np
import pandas as pd

from banklens.config import Settings
from banklens.log import get_logger
from banklens.ml import fraud
from banklens.ml.common import load_model, psi, psi_status, read, save_report, to_category

log = get_logger("ml.monitoring")


def run(settings: Settings) -> dict:
    df = read(settings, f"SELECT event_date, {', '.join(fraud.FEATURES)} FROM ml.ml_fraud_features")
    df["event_date"] = pd.to_datetime(df["event_date"])
    df = to_category(df, fraud.CAT)
    ref = df[(df["event_date"] >= fraud.TRAIN_START) & (df["event_date"] < fraud.TRAIN_END)]
    last_month = df["event_date"].max().to_period("M")
    cur = df[df["event_date"].dt.to_period("M") == last_month]
    model = load_model(settings, "fraud")
    rows = []
    for f in fraud.NUM:
        v = psi(ref[f].values, cur[f].values)
        rows.append({"feature": f, "psi": round(v, 4), "status": psi_status(v)})
    s_ref = model.predict_proba(ref.sample(min(len(ref), 200_000), random_state=0)[fraud.FEATURES])[:, 1]
    s_cur = model.predict_proba(cur[fraud.FEATURES])[:, 1]
    score_psi = psi(np.log10(np.clip(s_ref, 1e-6, 1)), np.log10(np.clip(s_cur, 1e-6, 1)))
    rows.sort(key=lambda r: -r["psi"])
    # dérive mensuelle de la part e-commerce (variable connue pour bouger) : série pour le tableau de bord
    monthly = df.groupby(df["event_date"].dt.to_period("M")).agg(ecom_share=("is_ecom", "mean"), n=("is_ecom", "size"))
    trend = [{"month": str(k), "ecom_share_pct": round(100 * v, 2),
              "psi": round(psi(ref["is_ecom"].values, df.loc[df["event_date"].dt.to_period("M") == k, "is_ecom"].values), 4)}
             for k, v in monthly["ecom_share"].items()]
    report = {"model": "fraud", "reference": f"{fraud.TRAIN_START} → {fraud.TRAIN_END}", "current": str(last_month),
              "score_psi": round(score_psi, 4), "score_status": psi_status(score_psi), "features": rows,
              "ecom_trend": trend,
              "rule": "PSI < 0,10 stable · 0,10–0,25 à surveiller · > 0,25 dérive (réentraînement)"}
    save_report(settings, "monitoring", report)
    worst = rows[0]
    log.info("surveillance : PSI du score %.3f (%s) · variable la plus instable %s = %.3f (%s)",
             score_psi, psi_status(score_psi), worst["feature"], worst["psi"], worst["status"])
    return {"score_psi": round(score_psi, 4), "worst_feature": worst["feature"], "worst_psi": worst["psi"]}
