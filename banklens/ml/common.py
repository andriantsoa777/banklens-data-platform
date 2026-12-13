"""Outils partagés des modèles : lecture du feature store, métriques, registre de modèles."""
from __future__ import annotations

import hashlib
import json
import pickle
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score, roc_curve

from banklens.config import Settings


def read(settings: Settings, sql: str) -> pd.DataFrame:
    with duckdb.connect(str(settings.warehouse), read_only=True) as con:
        return con.execute(sql).df()


def write_table(settings: Settings, table: str, df: pd.DataFrame) -> None:
    with duckdb.connect(str(settings.warehouse)) as con:
        con.execute("CREATE SCHEMA IF NOT EXISTS ml")
        con.register("_df", df)
        con.execute(f"CREATE OR REPLACE TABLE {table} AS SELECT * FROM _df")
        con.unregister("_df")


def ks_stat(y, p) -> float:
    fpr, tpr, _ = roc_curve(y, p)
    return float(np.max(tpr - fpr))


def binary_metrics(y, p) -> dict:
    auc = roc_auc_score(y, p)
    return {"roc_auc": round(float(auc), 4), "gini": round(float(2 * auc - 1), 4),
            "pr_auc": round(float(average_precision_score(y, p)), 4), "ks": round(ks_stat(y, p), 4),
            "n": int(len(y)), "positives": int(np.sum(y)), "base_rate": round(float(np.mean(y)), 5)}


def curve_points(x, y, n=60) -> list[list[float]]:
    """Sous-échantillonne une courbe pour l'affichage."""
    x, y = np.asarray(x), np.asarray(y)
    idx = np.unique(np.linspace(0, len(x) - 1, min(n, len(x))).astype(int))
    return [[round(float(x[i]), 4), round(float(y[i]), 4)] for i in idx]


def psi(expected: np.ndarray, actual: np.ndarray, bins: int = 10) -> float:
    """Population Stability Index : < 0,10 stable · 0,10–0,25 à surveiller · > 0,25 dérive."""
    expected, actual = np.asarray(expected, float), np.asarray(actual, float)
    expected, actual = expected[~np.isnan(expected)], actual[~np.isnan(actual)]
    if len(expected) == 0 or len(actual) == 0:
        return float("nan")
    edges = np.unique(np.quantile(expected, np.linspace(0, 1, bins + 1)))
    if len(edges) < 3:  # variable quasi binaire : une case par valeur
        vals = np.union1d(np.unique(expected), np.unique(actual))
        e = np.array([(expected == v).mean() for v in vals])
        a = np.array([(actual == v).mean() for v in vals])
    else:
        edges[0], edges[-1] = -np.inf, np.inf
        e = np.histogram(expected, edges)[0] / len(expected)
        a = np.histogram(actual, edges)[0] / len(actual)
    e, a = np.clip(e, 1e-4, None), np.clip(a, 1e-4, None)
    return float(np.sum((a - e) * np.log(a / e)))


def psi_status(v: float) -> str:
    return "stable" if v < 0.10 else ("à surveiller" if v < 0.25 else "dérive")


def register(settings: Settings, name: str, model, meta: dict) -> dict:
    """Enregistre l'artefact (pickle) et ajoute une version au registre (models/registry.json)."""
    settings.models.mkdir(parents=True, exist_ok=True)
    blob = pickle.dumps(model)
    digest = hashlib.sha256(blob).hexdigest()[:12]
    now = datetime.now(UTC)
    version = f"{now:%Y%m%d.%H%M}-{digest[:6]}"
    path = settings.models / f"{name}.pkl"
    path.write_bytes(blob)
    reg_path = settings.models / "registry.json"
    reg = json.loads(reg_path.read_text()) if reg_path.exists() else {"models": {}}
    entry = {"name": name, "version": version, "artifact": path.name, "sha256_12": digest,
             "trained_at": now.isoformat(timespec="seconds"), **meta}
    history = reg["models"].get(name, {}).get("history", [])
    history = ([{"version": h["version"], "trained_at": h["trained_at"], "headline": h.get("headline")}
                for h in [reg["models"][name]["champion"]]] if name in reg["models"] else []) + history
    reg["models"][name] = {"champion": entry, "history": history[:10]}
    reg_path.write_text(json.dumps(reg, indent=2, ensure_ascii=False, default=str))
    return entry


def save_report(settings: Settings, name: str, report: dict) -> None:
    out = settings.reports / "ml"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{name}.json").write_text(json.dumps(report, indent=2, ensure_ascii=False, default=float))


def load_model(settings: Settings, name: str):
    return pickle.loads((settings.models / f"{name}.pkl").read_bytes())


def to_category(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    df = df.copy()
    for c in cols:
        df[c] = df[c].astype("category")
    return df


def as_path(p) -> Path:
    return Path(p)
