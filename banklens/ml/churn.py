"""Prédiction d'attrition à 90 jours + ciblage d'une campagne de rétention.

Une ligne = un client actif photographié en fin de mois ; cible = il clôture tous ses comptes dans les 90 jours.
Entraînement sur les photos anciennes, test sur les photos récentes (découpage temporel).
La valeur métier est mesurée par le « lift » : combien de partants en plus on touche en appelant les 10 %
de clients les plus à risque plutôt que 10 % pris au hasard.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.inspection import permutation_importance

from banklens.config import Settings
from banklens.log import get_logger
from banklens.ml.common import binary_metrics, read, register, save_report, to_category, write_table

log = get_logger("ml.churn")
NUM = ["n_tx_1m", "n_tx_3m", "n_tx_6m", "spend_1m", "spend_3m", "complaints_3m", "unresolved_3m",
       "avg_satisfaction_3m", "fees_3m", "days_negative_3m", "avg_balance_3m", "eom_savings_balance", "income_3m",
       "digital_share_6m", "age", "monthly_income", "tenure_months", "n_products", "activity_trend", "days_since_last_tx"]
CAT = ["segment", "acquisition_channel"]
FEATURES = NUM + CAT
LABELS = {"n_tx_1m": "Paiements du dernier mois", "activity_trend": "Tendance d'activité", "days_since_last_tx": "Jours depuis le dernier paiement",
          "complaints_3m": "Réclamations 3 mois", "avg_satisfaction_3m": "Satisfaction 3 mois", "unresolved_3m": "Demandes non résolues",
          "tenure_months": "Ancienneté", "age": "Âge", "n_products": "Nombre de produits", "segment": "Segment", "spend_1m": "Dépenses du mois",
          "n_tx_3m": "Paiements 3 mois", "n_tx_6m": "Paiements 6 mois", "spend_3m": "Dépenses 3 mois", "fees_3m": "Frais 3 mois",
          "days_negative_3m": "Jours à découvert 3 mois", "avg_balance_3m": "Solde moyen 3 mois", "eom_savings_balance": "Épargne",
          "income_3m": "Revenus 3 mois", "digital_share_6m": "Part digitale", "monthly_income": "Revenu mensuel",
          "acquisition_channel": "Canal d'acquisition"}
TEST_FROM = "2026-04-01"


def train(settings: Settings) -> dict:
    df = read(settings, f"SELECT customer_id, snapshot_date, churn_90d, {', '.join(FEATURES)} FROM ml.ml_churn_features")
    df["snapshot_date"] = pd.to_datetime(df["snapshot_date"])
    df = to_category(df, CAT)
    y = df["churn_90d"].astype(int).values
    tr = (df["snapshot_date"] < TEST_FROM).values
    te = ~tr
    log.info("attrition : %d photos d'entraînement (%.2f %% partants), %d de test", tr.sum(), 100 * y[tr].mean(), te.sum())
    model = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=60,
                                           l2_regularization=1.0, categorical_features="from_dtype", random_state=7,
                                           early_stopping=True, validation_fraction=0.15, n_iter_no_change=25)
    model.fit(df.loc[tr, FEATURES], y[tr])
    p = model.predict_proba(df.loc[te, FEATURES])[:, 1]
    yt = y[te]
    metrics = binary_metrics(yt, p)
    order = np.argsort(-p)
    cum = np.cumsum(yt[order]) / max(yt.sum(), 1)
    pct = np.arange(1, len(p) + 1) / len(p)
    gains = [[round(float(x), 3), round(float(np.interp(x, pct, cum)), 4)] for x in np.linspace(0, 1, 21)]
    top10 = float(np.interp(0.10, pct, cum))
    deciles = pd.DataFrame({"p": p, "y": yt}).assign(d=lambda d: pd.qcut(d["p"].rank(method="first"), 10, labels=False))
    dec = deciles.groupby("d").agg(rate=("y", "mean"), pred=("p", "mean")).reset_index()
    pi = permutation_importance(model, df.loc[te, FEATURES], yt, scoring="roc_auc", n_repeats=3, random_state=0)
    imp = sorted(zip(FEATURES, pi.importances_mean, strict=False), key=lambda x: -x[1])[:10]

    # scoring des clients actifs aujourd'hui
    cur = read(settings, f"SELECT customer_id, segment, acquisition_channel, "
                         f"{', '.join(c for c in NUM if c not in ('activity_trend', 'days_since_last_tx', 'n_products', 'tenure_months'))}, "
                         "last_tx_date, snapshot_date FROM ml.ml_churn_scoring_base")
    cur["activity_trend"] = cur["n_tx_1m"] / (cur["n_tx_3m"] / 3).replace(0, np.nan)
    cur["days_since_last_tx"] = (pd.to_datetime(cur["snapshot_date"]) - pd.to_datetime(cur["last_tx_date"])).dt.days.fillna(999)
    prods = read(settings, "SELECT customer_id, n_active_accounts AS n_products, signup_date FROM gold.dim_customer")
    cur = cur.drop(columns=["tenure_months"], errors="ignore").merge(prods, on="customer_id", how="left")
    cur["tenure_months"] = ((pd.to_datetime(cur["snapshot_date"]) - pd.to_datetime(cur["signup_date"])).dt.days / 30.44).astype(int)
    for c in CAT:
        cur[c] = pd.Categorical(cur[c], categories=df[c].cat.categories)
    cur["churn_probability"] = model.predict_proba(cur[FEATURES])[:, 1]
    q = cur["churn_probability"].quantile([0.8, 0.95]).values
    cur["churn_risk"] = np.select([cur["churn_probability"] >= q[1], cur["churn_probability"] >= q[0]], ["Élevé", "Modéré"], "Faible")
    write_table(settings, "ml.churn_scores", cur[["customer_id", "churn_probability", "churn_risk"]])

    # campagne : quelle profondeur de ciblage maximise le gain net ? (valeur client sur 3 ans, 30 % de rétention, 15 € / contact)
    annual_value = float(read(settings, "SELECT sum(net_banking_income) / avg(customers_in_book) AS v FROM gold.mart_kpi_monthly "
                                        "WHERE month_start > DATE '2025-11-30'")["v"].iloc[0])
    save_rate, cost_contact, years = 0.30, 15.0, 3
    probs = np.sort(cur["churn_probability"].values)[::-1]
    cum_p = np.cumsum(probs)
    curve = []
    for d in np.arange(1, 41) / 100:
        k = max(1, int(d * len(probs)))
        net = save_rate * cum_p[k - 1] * annual_value * years - cost_contact * k
        curve.append([round(float(d), 2), round(float(net), 0)])
    best_d, best_net = max(curve, key=lambda x: x[1])
    n_call = max(1, int(best_d * len(probs)))
    exp_churners = float(cum_p[n_call - 1])
    campaign = {"optimal_depth_pct": round(100 * best_d, 0), "customers_called": n_call,
                "expected_churners_reached": round(exp_churners, 1),
                "random_expected": round(float(probs.mean() * n_call), 1),
                "customers_saved": round(save_rate * exp_churners, 1), "annual_value_per_customer_eur": round(annual_value, 0),
                "value_saved_eur": round(save_rate * exp_churners * annual_value * years, 0),
                "campaign_cost_eur": round(cost_contact * n_call, 0), "net_gain_eur": best_net, "curve": curve,
                "assumptions": f"30 % des partants contactés restent ; {cost_contact:.0f} € par contact ; valeur = PNB annuel moyen par client sur {years} ans"}
    report = {"model": "HistGradientBoostingClassifier", "test_from": TEST_FROM, "test_metrics": metrics,
              "lift_top10": round(top10 / 0.10, 2), "capture_top10_pct": round(100 * top10, 1),
              "capture_top20_pct": round(100 * float(np.interp(0.20, pct, cum)), 1), "gains": gains,
              "deciles": [{"decile": int(r.d) + 1, "observed_pct": round(100 * r.rate, 2), "predicted_pct": round(100 * r.pred, 2)}
                          for r in dec.itertuples()],
              "feature_importance": [{"feature": f, "label": LABELS.get(f, f), "importance": round(float(v), 4)} for f, v in imp],
              "scored_customers": int(len(cur)),
              "risk_distribution": cur["churn_risk"].value_counts().to_dict(), "campaign": campaign}
    save_report(settings, "churn", report)
    register(settings, "churn", model, {"features": FEATURES, "headline": f"AUC {metrics['roc_auc']:.3f}", "metrics": metrics})
    log.info("attrition : AUC %.3f · lift top 10 %% = %.1f (capte %.0f %% des partants)",
             metrics["roc_auc"], report["lift_top10"], report["capture_top10_pct"])
    return {"auc": metrics["roc_auc"], "lift_top10": report["lift_top10"]}
