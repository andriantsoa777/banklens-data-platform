"""API de scoring BankLens : sert les modèles champions du registre et la vue client 360°.

    uvicorn api.main:app --reload      # puis http://localhost:8000/docs
"""
from __future__ import annotations

import json
import math
from functools import lru_cache

import duckdb
import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from banklens import __version__
from banklens.config import get_settings
from banklens.ml import credit as credit_mod
from banklens.ml import fraud as fraud_mod
from banklens.ml.common import load_model

app = FastAPI(title="BankLens API", version=__version__,
              description="Scoring temps réel (fraude, crédit) et vue client 360° à partir de l'entrepôt BankLens.")


@lru_cache
def registry() -> dict:
    p = get_settings().models / "registry.json"
    if not p.exists():
        raise HTTPException(503, "Aucun modèle entraîné : lancez `make run`.")
    return json.loads(p.read_text())["models"]


@lru_cache
def model(name: str):
    registry()
    return load_model(get_settings(), name)


class FraudRequest(BaseModel):
    amount: float = Field(..., gt=0, examples=[640.0])
    hour: int = Field(..., ge=0, le=23, examples=[3])
    dow: int = Field(3, ge=1, le=7)
    is_foreign: int = Field(0, ge=0, le=1, examples=[1])
    merchant_high_risk: int = Field(0, ge=0, le=1, examples=[1])
    channel: str = Field("POS", examples=["ECOM"], description="POS, CONTACTLESS, ECOM ou ATM")
    category: str = Field("Supermarché", examples=["Électronique"])
    n_tx_1h: int = 0
    n_tx_24h: int = 2
    amount_prev_24h: float = 60.0
    n_foreign_prev_24h: int = 0
    avg_amount_90d: float | None = Field(45.0, examples=[48.0])
    n_tx_90d: int = 40
    secs_since_prev: float | None = 20_000
    is_new_merchant: int = 0
    is_new_country: int = 0


class CreditRequest(BaseModel):
    debt_to_income: float = Field(..., ge=0, le=1, examples=[0.31])
    age_at_origination: int = Field(..., ge=18, le=90, examples=[29])
    tenure_months: int = Field(36, ge=0)
    avg_balance_90d: float = 1200
    min_balance_90d: float = -150
    days_negative_90d: int = 6
    savings_at_origination: float = 2500
    n_income_90d: int = 3
    income_cv_90d: float = 0.05
    agios_90d: float = 12
    card_spend_to_income: float = 0.35
    complaints_90d: int = 0
    term_months: int = 48
    principal: float = 12000
    declared_income: float = 2300
    product: str = Field("CONSOMMATION", examples=["CONSOMMATION"])
    employment: str = Field("CDI", examples=["CDD"])
    segment: str = "PARTICULIER"


@app.get("/health")
def health() -> dict:
    reg = registry()
    return {"status": "ok", "version": __version__, "models": {k: v["champion"]["version"] for k, v in reg.items()}}


@app.get("/models")
def models() -> dict:
    return {k: {x: v["champion"].get(x) for x in ("version", "trained_at", "headline", "metrics", "sha256_12")}
            for k, v in registry().items()}


@app.post("/score/fraud")
def score_fraud(r: FraudRequest) -> dict:
    m = model("fraud")
    champ = registry()["fraud"]["champion"]
    row = r.model_dump()
    row["log_amount"] = math.log1p(r.amount)
    row["is_night"] = int(r.hour < 6)
    row["is_ecom"] = int(r.channel.upper() == "ECOM")
    row["is_atm"] = int(r.channel.upper() == "ATM")
    row["amount_ratio_90d"] = r.amount / r.avg_amount_90d if r.avg_amount_90d else np.nan
    X = pd.DataFrame([row])[fraud_mod.FEATURES]
    X["category"] = pd.Categorical(X["category"], categories=champ["categories"])
    p = float(m.predict_proba(X)[:, 1][0])
    reasons = [txt for cond, txt in [
        (row["amount_ratio_90d"] and row["amount_ratio_90d"] > 4, "montant très supérieur aux habitudes"),
        (r.is_foreign and r.merchant_high_risk, "commerçant étranger à risque"),
        (row["is_night"], "paiement de nuit"), (r.n_tx_1h >= 2, "rafale de paiements"),
        (r.is_new_country, "nouveau pays pour cette carte")] if cond]
    return {"fraud_probability": round(p, 5), "threshold": champ["threshold"],
            "decision": "ALERTE" if p >= champ["threshold"] else "ACCEPTER", "signals": reasons,
            "model_version": champ["version"]}


@app.post("/score/credit")
def score_credit(r: CreditRequest) -> dict:
    sc = model("credit")
    X = pd.DataFrame([r.model_dump()])
    score = float(sc.score(X)[0])
    pd9 = float(sc.predict_proba(X)[:, 1][0])
    points = []
    table = sc.table()
    for col in sc.selected_:
        b = sc._bin(col, X[col]).iloc[0]
        label = sc.bin_labels_[col].get(b, b)
        pts = next((t["points"] for t in table if t["variable"] == col and t["bin"] == label), None)
        points.append({"variable": credit_mod.LABELS.get(col, col), "tranche": label, "points": pts})
    return {"score": round(score), "grade": str(credit_mod.grade(np.array([score]))[0]), "pd_9m": round(pd9, 4),
            "detail": sorted(points, key=lambda x: x["points"] or 0), "model_version": registry()["credit"]["champion"]["version"]}


@app.get("/customers/{customer_id}")
def customer(customer_id: str) -> dict:
    s = get_settings()
    with duckdb.connect(str(s.warehouse), read_only=True) as con:
        df = con.execute("""
            SELECT c.*, ch.churn_probability, ch.churn_risk, sg.persona
            FROM gold.mart_customer_360 c
            LEFT JOIN ml.churn_scores ch USING (customer_id)
            LEFT JOIN ml.customer_segments sg USING (customer_id)
            WHERE c.customer_id = ?""", [customer_id]).df()
    if df.empty:
        raise HTTPException(404, f"client {customer_id} inconnu")
    rec = df.iloc[0].to_dict()
    return json.loads(json.dumps(rec, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o)))
