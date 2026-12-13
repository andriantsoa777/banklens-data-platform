"""Segmentation comportementale (K-means) des clients actifs, traduite en personas lisibles par le marketing."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

from banklens.config import Settings
from banklens.log import get_logger
from banklens.ml.common import read, register, save_report, write_table

log = get_logger("ml.segments")
FEATURES = ["age", "tenure_months", "monthly_income", "avg_monthly_spend_3m", "avg_monthly_tx_3m", "ecom_share_3m",
            "current_balance", "savings_balance", "n_products", "digital_share", "loans_outstanding"]
LOG = ["monthly_income", "avg_monthly_spend_3m", "savings_balance", "loans_outstanding"]


def _name(profile: pd.DataFrame) -> dict[int, str]:
    """Nomme chaque groupe d'après ses écarts à la moyenne (z-scores des centres), sans doublon."""
    z = (profile - profile.mean()) / profile.std(ddof=0).replace(0, 1)
    rules = [
        ("Patrimoniaux", z["savings_balance"] + z["monthly_income"]),
        ("Fragiles", -z["current_balance"] - 0.5 * z["savings_balance"] - 0.5 * z["monthly_income"]),
        ("Digitaux actifs", z["ecom_share_3m"] + z["avg_monthly_tx_3m"] - 0.5 * z["age"]),
        ("Seniors fidèles", z["age"] + z["tenure_months"]),
        ("Emprunteurs", z["loans_outstanding"]),
        ("Peu engagés", -z["avg_monthly_tx_3m"] - z["n_products"]),
    ]
    names, taken = {}, set()
    for _ in range(len(profile)):
        best = max(((r[0], k, r[1][k]) for r in rules if r[0] not in taken for k in profile.index if k not in names),
                   key=lambda t: t[2], default=None)
        if best is None:
            break
        names[best[1]] = best[0]
        taken.add(best[0])
    for k in profile.index:
        names.setdefault(k, "Classiques")
    return names


def train(settings: Settings) -> dict:
    df = read(settings, "SELECT * FROM ml.ml_segmentation_features")
    X = df[FEATURES].astype(float)
    X = X.fillna(X.median()).copy()  # revenu inconnu → médiane (0 créerait un faux groupe « sans revenu »)
    for c in LOG:
        X[c] = np.sign(X[c]) * np.log1p(np.abs(X[c]))
    Xs = StandardScaler().fit_transform(X)
    rng = np.random.default_rng(0)
    samp = rng.choice(len(Xs), size=min(3000, len(Xs)), replace=False)
    sil = {}
    for k in range(3, 8):
        km = KMeans(n_clusters=k, n_init=10, random_state=0).fit(Xs)
        sil[k] = float(silhouette_score(Xs[samp], km.labels_[samp]))
    k = max((kk for kk in sil if 4 <= kk <= 6), key=lambda kk: sil[kk])
    km = KMeans(n_clusters=k, n_init=20, random_state=0).fit(Xs)
    df["cluster"] = km.labels_
    prof = df.groupby("cluster")[FEATURES].mean()
    names = _name(prof)
    df["persona"] = df["cluster"].map(names)
    write_table(settings, "ml.customer_segments", df[["customer_id", "cluster", "persona"]])
    out = df.groupby("persona").agg(customers=("customer_id", "count"), **{f: (f, "mean") for f in FEATURES}).reset_index()
    out["share_pct"] = (100 * out["customers"] / len(df)).round(1)
    report = {"k": k, "silhouette": {str(a): round(b, 3) for a, b in sil.items()},
              "personas": out.round(2).sort_values("customers", ascending=False).to_dict("records")}
    save_report(settings, "segments", report)
    register(settings, "segments", km, {"features": FEATURES, "headline": f"k={k}, silhouette {sil[k]:.2f}"})
    log.info("segmentation : k=%d (silhouette %.2f) → %s", k, sil[k], ", ".join(sorted(set(names.values()))))
    return {"k": k, "silhouette": round(sil[k], 3)}
