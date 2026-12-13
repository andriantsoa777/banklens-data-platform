"""Détection de fraude carte en temps réel.

Choix
  * Découpage TEMPOREL (passé → futur), jamais aléatoire : en production on prédit demain avec hier.
  * Étiquettes mûres seulement : une fraude est connue ~10 jours après en moyenne ; les 30 derniers jours sont
    exclus de l'entraînement et de l'évaluation (sinon des fraudes pas encore déclarées compteraient comme saines).
  * Seuil choisi par le COÛT sur la période de validation : fraude manquée = montant perdu, alerte = 5 € de
    traitement. On ne maximise pas une métrique abstraite, on minimise une perte.
  * Référence : une règle métier « à la main » (montant élevé à l'étranger ou e-commerce de nuit).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.inspection import permutation_importance
from sklearn.metrics import precision_recall_curve

from banklens.config import Settings
from banklens.log import get_logger
from banklens.ml.common import binary_metrics, curve_points, read, register, save_report, to_category

log = get_logger("ml.fraud")

NUM = ["amount", "log_amount", "hour", "dow", "is_night", "is_foreign", "merchant_high_risk", "is_ecom", "is_atm",
       "n_tx_1h", "n_tx_24h", "amount_prev_24h", "n_foreign_prev_24h", "avg_amount_90d", "n_tx_90d",
       "secs_since_prev", "is_new_merchant", "is_new_country", "amount_ratio_90d"]
CAT = ["category"]
FEATURES = NUM + CAT
REVIEW_COST = 5.0
TRAIN_START, TRAIN_END, VALID_END = "2025-04-01", "2026-05-01", "2026-08-01"  # 3 premiers mois = montée en charge des fenêtres 90 j


def rule_baseline(df: pd.DataFrame) -> np.ndarray:
    return (((df["amount"] > 300) & (df["is_foreign"] == 1)) | ((df["is_ecom"] == 1) & (df["is_night"] == 1))).astype(int).values


def cost(y, amount, alert) -> float:
    return float(np.sum(amount * ((y == 1) & (alert == 0))) + REVIEW_COST * np.sum(alert))


def train(settings: Settings) -> dict:
    df = read(settings, f"SELECT {', '.join(FEATURES)}, event_id, event_date, is_fraud FROM ml.ml_fraud_features "
                        "WHERE label_mature ORDER BY event_ts")
    df["event_date"] = pd.to_datetime(df["event_date"])
    df = to_category(df, CAT)
    y = df["is_fraud"].astype(int).values
    tr = ((df["event_date"] >= TRAIN_START) & (df["event_date"] < TRAIN_END)).values
    va = ((df["event_date"] >= TRAIN_END) & (df["event_date"] < VALID_END)).values
    te = (df["event_date"] >= VALID_END).values
    log.info("fraude : train %d (%d fraudes) · validation %d · test %d (%d fraudes)",
             tr.sum(), y[tr].sum(), va.sum(), te.sum(), y[te].sum())

    model = HistGradientBoostingClassifier(max_iter=400, learning_rate=0.05, max_leaf_nodes=31, l2_regularization=1.0,
                                           min_samples_leaf=40, categorical_features="from_dtype", early_stopping=True,
                                           validation_fraction=0.15, n_iter_no_change=30, random_state=7)
    model.fit(df.loc[tr, FEATURES], y[tr])
    p_va = model.predict_proba(df.loc[va, FEATURES])[:, 1]
    p_te = model.predict_proba(df.loc[te, FEATURES])[:, 1]

    # seuil au coût minimal sur la validation
    amt_va = df.loc[va, "amount"].values
    grid = np.unique(np.quantile(p_va, np.linspace(0.90, 0.99995, 400)))
    costs = [cost(y[va], amt_va, (p_va >= t).astype(int)) for t in grid]
    thr = float(grid[int(np.argmin(costs))])

    amt_te = df.loc[te, "amount"].values
    alert = (p_te >= thr).astype(int)
    rule = rule_baseline(df.loc[te])
    yt = y[te]
    days = df.loc[te, "event_date"].nunique()

    def ops(a):
        tp = int(np.sum(a & yt))
        return {"alerts": int(a.sum()), "alerts_per_day": round(a.sum() / days, 1),
                "precision": round(tp / max(a.sum(), 1), 4), "recall": round(tp / max(yt.sum(), 1), 4),
                "fraud_amount_caught_pct": round(100 * amt_te[(a == 1) & (yt == 1)].sum() / max(amt_te[yt == 1].sum(), 1), 1),
                "cost_eur": round(cost(yt, amt_te, a), 0)}

    no_model_cost = cost(yt, amt_te, np.zeros_like(yt))
    m_ops, r_ops = ops(alert), ops(rule)
    metrics = binary_metrics(yt, p_te)
    prec, rec, _ = precision_recall_curve(yt, p_te)
    sample = np.random.default_rng(0).choice(np.where(te)[0], size=min(60_000, te.sum()), replace=False)
    pi = permutation_importance(model, df.loc[sample, FEATURES], y[sample], scoring="average_precision",
                                n_repeats=3, random_state=0)
    imp = sorted(zip(FEATURES, pi.importances_mean, strict=False), key=lambda x: -x[1])[:12]

    report = {
        "model": "HistGradientBoostingClassifier", "split": {"train_from": TRAIN_START, "train_until": TRAIN_END, "valid_until": VALID_END,
                                                             "test": "2026-08-01 → 2026-10-31"},
        "test_metrics": metrics, "threshold": round(thr, 5), "model_ops": m_ops, "rule_ops": r_ops,
        "rule_metrics": binary_metrics(yt, rule),
        "cost_no_detection_eur": round(no_model_cost, 0),
        "savings_vs_rule_eur": round(r_ops["cost_eur"] - m_ops["cost_eur"], 0),
        "savings_vs_nothing_eur": round(no_model_cost - m_ops["cost_eur"], 0),
        "pr_curve": curve_points(rec[::-1], prec[::-1], 80),
        "feature_importance": [{"feature": f, "importance": round(float(v), 4)} for f, v in imp],
        "score_hist": {
            "legit": np.histogram(np.log10(np.clip(p_te[yt == 0], 1e-6, 1)), bins=30, range=(-6, 0))[0].tolist(),
            "fraud": np.histogram(np.log10(np.clip(p_te[yt == 1], 1e-6, 1)), bins=30, range=(-6, 0))[0].tolist(),
        },
        "n_iter": int(model.n_iter_),
    }
    save_report(settings, "fraud", report)
    register(settings, "fraud", model, {
        "features": FEATURES, "threshold": thr, "headline": f"PR-AUC {metrics['pr_auc']:.3f}",
        "metrics": metrics, "train_window": f"→ {TRAIN_END}", "categories": list(df["category"].cat.categories)})
    log.info("fraude : PR-AUC %.3f · ROC-AUC %.3f · rappel %.0f %% · précision %.0f %% · %s alertes/jour",
             metrics["pr_auc"], metrics["roc_auc"], 100 * m_ops["recall"], 100 * m_ops["precision"], m_ops["alerts_per_day"])
    return {"pr_auc": metrics["pr_auc"], "recall": m_ops["recall"], "precision": m_ops["precision"]}
