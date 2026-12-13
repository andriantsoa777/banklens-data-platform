"""Score de crédit (probabilité de défaut à 9 mois) sous forme de grille de score.

Pourquoi une grille WoE + régression logistique plutôt qu'un modèle « boîte noire » :
  * c'est le standard des banques pour l'octroi (explicable au client, auditable par le régulateur) ;
  * chaque variable rapporte des points : un conseiller peut lire pourquoi un dossier est refusé.
Un gradient boosting sert de « challenger » : s'il ne fait pas nettement mieux, la grille reste en place.
La note interne historique (legacy_grade A→E) sert de référence à battre.

Validation : hors période (dossiers les plus récents) + validation croisée 5 plis répétée pour la stabilité ;
le découpage en classes (binning) est réappris dans chaque pli pour éviter toute fuite.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, ClassifierMixin
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score, roc_curve
from sklearn.model_selection import RepeatedStratifiedKFold

from banklens.config import Settings
from banklens.log import get_logger
from banklens.ml.common import binary_metrics, curve_points, read, register, save_report, write_table

log = get_logger("ml.credit")

NUM = ["debt_to_income", "age_at_origination", "tenure_months", "avg_balance_90d", "min_balance_90d",
       "days_negative_90d", "savings_at_origination", "n_income_90d", "income_cv_90d", "agios_90d",
       "card_spend_to_income", "complaints_90d", "term_months", "principal", "declared_income"]
CAT = ["product", "employment", "segment"]
LABELS = {
    "debt_to_income": "Taux d'effort (mensualité / revenu)", "age_at_origination": "Âge", "tenure_months": "Ancienneté (mois)",
    "avg_balance_90d": "Solde moyen 90 j", "min_balance_90d": "Solde minimum 90 j", "days_negative_90d": "Jours à découvert 90 j",
    "savings_at_origination": "Épargne à l'octroi", "n_income_90d": "Revenus reçus 90 j", "income_cv_90d": "Irrégularité des revenus",
    "agios_90d": "Agios 90 j", "card_spend_to_income": "Dépenses carte / revenu", "complaints_90d": "Réclamations 90 j",
    "term_months": "Durée (mois)", "principal": "Montant emprunté", "declared_income": "Revenu déclaré",
    "product": "Produit", "employment": "Situation professionnelle", "segment": "Segment client",
}
PDO, BASE_SCORE, BASE_ODDS = 40, 600, 30  # 600 points = 30 bons pour 1 mauvais ; +40 points = cote doublée
GRADES = [(680, "A"), (640, "B"), (600, "C"), (560, "D"), (-1e9, "E")]


def _fmt_edge(v: float) -> str:
    """Bornes lisibles : entiers sans décimales, montants avec séparateur de milliers, virgule décimale."""
    if abs(v) >= 100 or float(v).is_integer():
        return f"{v:,.0f}".replace(",", "\u202f")
    return f"{v:.2f}".replace(".", ",")


class Scorecard(BaseEstimator, ClassifierMixin):
    """Binning par quantiles → WoE → régression logistique → points."""

    def __init__(self, bins: int = 5, min_iv: float = 0.02, C: float = 0.5):
        self.bins, self.min_iv, self.C = bins, min_iv, C

    def _bin(self, col: str, x: pd.Series) -> pd.Series:
        if col in CAT:
            return x.astype(str).fillna("NA")
        edges = self.edges_[col]
        return pd.Series(np.searchsorted(edges, x.fillna(-1e18).values, side="right"), index=x.index).astype(str)

    def fit(self, X: pd.DataFrame, y):
        y = np.asarray(y)
        self.classes_ = np.array([0, 1])
        self.edges_, self.woe_, self.iv_, self.bin_labels_ = {}, {}, {}, {}
        good, bad = (y == 0).sum(), (y == 1).sum()
        for col in NUM + CAT:
            if col in NUM:
                q = np.unique(np.nanquantile(X[col].astype(float), np.linspace(0, 1, self.bins + 1))[1:-1])
                self.edges_[col] = q
            b = self._bin(col, X[col])
            t = pd.DataFrame({"b": b.values, "y": y}).groupby("b")["y"].agg(["sum", "count"])
            t["bad"], t["good"] = t["sum"] + 0.5, t["count"] - t["sum"] + 0.5
            t["woe"] = np.log((t["good"] / good) / (t["bad"] / bad))
            t["iv"] = ((t["good"] / good) - (t["bad"] / bad)) * t["woe"]
            self.woe_[col] = t["woe"].to_dict()
            self.iv_[col] = float(t["iv"].sum())
            if col in NUM:
                e = self.edges_[col]
                f = _fmt_edge
                lab = {str(i): (f"< {f(e[0])}" if i == 0 else (f"≥ {f(e[-1])}" if i == len(e) else f"{f(e[i-1])} – {f(e[i])}"))
                       for i in range(len(e) + 1)}
                self.bin_labels_[col] = lab
            else:
                self.bin_labels_[col] = {k: k for k in self.woe_[col]}
        self.selected_ = [c for c in NUM + CAT if self.iv_[c] >= self.min_iv]
        W = self._woe(X)
        self.lr_ = LogisticRegression(alpha=1.0 / self.C, max_iter=2000).fit(W, 1 - y)  # cible : « bon payeur »
        return self

    def _woe(self, X: pd.DataFrame) -> np.ndarray:
        return np.column_stack([self._bin(c, X[c]).map(self.woe_[c]).fillna(0).values for c in self.selected_])

    def predict_proba(self, X):
        p_good = self.lr_.predict_proba(self._woe(X))[:, 1]
        return np.column_stack([p_good, 1 - p_good])

    def score(self, X) -> np.ndarray:  # noqa: D401 - points de la grille (plus haut = moins risqué)
        factor = PDO / np.log(2)
        offset = BASE_SCORE - factor * np.log(BASE_ODDS)
        logit = self.lr_.decision_function(self._woe(X))
        return offset + factor * logit

    def table(self) -> list[dict]:
        factor = PDO / np.log(2)
        offset = BASE_SCORE - factor * np.log(BASE_ODDS)
        k = len(self.selected_)
        rows = []
        for coef, col in zip(self.lr_.coef_[0], self.selected_, strict=False):
            for b, w in sorted(self.woe_[col].items(), key=lambda kv: (len(kv[0]), kv[0])):
                pts = factor * (coef * w + self.lr_.intercept_[0] / k) + offset / k
                row = {"variable": col, "label": LABELS.get(col, col), "bin": self.bin_labels_[col].get(b, b),
                       "woe": round(float(w), 3), "points": int(round(pts)), "iv": round(self.iv_[col], 3)}
                if col in NUM:  # bornes numériques [lo, hi) : permettent de rejouer la grille ailleurs (simulateur web)
                    e, i = self.edges_[col], int(b)
                    row["lo"] = None if i == 0 else float(e[i - 1])
                    row["hi"] = None if i == len(e) else float(e[i])
                else:
                    row["value"] = b
                rows.append(row)
        return rows


def grade(score: np.ndarray) -> np.ndarray:
    return np.select([score >= g[0] for g in GRADES], [g[1] for g in GRADES], default="E")


def load(settings: Settings) -> pd.DataFrame:
    df = read(settings, "SELECT * FROM ml.ml_credit_features ORDER BY origination_date")
    df["origination_date"] = pd.to_datetime(df["origination_date"])
    return df


def train(settings: Settings) -> dict:
    df = load(settings)
    df = df[df["has_history"]].reset_index(drop=True)  # encours antérieur à 2025 : pas d'historique de compte
    obs = df[df["is_observable"]].reset_index(drop=True)
    y = obs["default_in_horizon"].astype(int).values
    cut = obs["origination_date"].quantile(0.72)
    tr, te = (obs["origination_date"] < cut).values, (obs["origination_date"] >= cut).values
    log.info("crédit : %d prêts observables (%d défauts, %.1f %%), hors période à partir du %s",
             len(obs), y.sum(), 100 * y.mean(), cut.date())

    sc = Scorecard().fit(obs[tr], y[tr])
    p_oot = sc.predict_proba(obs[te])[:, 1]
    Xh = obs[NUM + CAT].copy()
    for c in CAT:
        Xh[c] = Xh[c].astype("category")
    gbm = HistGradientBoostingClassifier(max_iter=200, learning_rate=0.05, max_depth=3, min_samples_leaf=25,
                                         categorical_features="from_dtype", random_state=7)
    gbm.fit(Xh[tr], y[tr])
    p_gbm = gbm.predict_proba(Xh[te])[:, 1]
    legacy = obs["legacy_grade"].map({"A": 0, "B": 1, "C": 2, "D": 3, "E": 4}).values

    cv_auc = []
    for k_tr, k_te in RepeatedStratifiedKFold(n_splits=5, n_repeats=3, random_state=0).split(obs, y):
        m = Scorecard().fit(obs.iloc[k_tr], y[k_tr])
        cv_auc.append(roc_auc_score(y[k_te], m.predict_proba(obs.iloc[k_te])[:, 1]))

    oot = binary_metrics(y[te], p_oot)
    oot["brier"] = round(float(brier_score_loss(y[te], p_oot)), 4)
    fpr, tpr, _ = roc_curve(y[te], p_oot)
    fpr_l, tpr_l, _ = roc_curve(y[te], legacy[te])

    # modèle final : toutes les données observables ; scores pour tous les prêts
    final = Scorecard().fit(obs, y)
    df["score"] = np.round(final.score(df), 0)
    df["pd_9m"] = final.predict_proba(df)[:, 1]
    df["grade"] = grade(df["score"].values)
    by_grade = (df[df["is_observable"]].groupby("grade")
                .agg(loans=("loan_id", "count"), defaults=("default_in_horizon", "sum"), avg_pd=("pd_9m", "mean"))
                .reset_index())
    by_grade["default_rate_pct"] = (100 * by_grade["defaults"] / by_grade["loans"]).round(2)
    by_grade["avg_pd_pct"] = (100 * by_grade["avg_pd"]).round(2)
    obs_scored = df[df["is_observable"]]
    calib = (obs_scored.assign(decile=pd.qcut(obs_scored["pd_9m"].rank(method="first"), 10, labels=False))
             .groupby("decile").agg(predicted=("pd_9m", "mean"), observed=("default_in_horizon", "mean")).reset_index())
    hist_bins = np.arange(440, 801, 20)
    report = {
        "model": "Grille de score WoE + régression logistique", "target": "défaut (3 impayés consécutifs) dans les 9 mois",
        "n_observable": int(len(obs)), "default_rate_pct": round(100 * float(y.mean()), 2),
        "oot_from": str(cut.date()), "oot_metrics": oot,
        "challenger_gbm_oot": binary_metrics(y[te], p_gbm),
        "legacy_grade_oot": binary_metrics(y[te], legacy[te]),
        "cv_auc_mean": round(float(np.mean(cv_auc)), 4), "cv_auc_std": round(float(np.std(cv_auc)), 4),
        "information_value": sorted([{"variable": c, "label": LABELS[c], "iv": round(v, 4), "selected": c in final.selected_}
                                     for c, v in final.iv_.items()], key=lambda r: -r["iv"]),
        "scorecard": final.table(), "by_grade": by_grade.drop(columns="avg_pd").to_dict("records"),
        "calibration": [{"decile": int(r.decile) + 1, "predicted_pct": round(100 * r.predicted, 2),
                         "observed_pct": round(100 * r.observed, 2)} for r in calib.itertuples()],
        "roc": curve_points(fpr, tpr, 50), "roc_legacy": curve_points(fpr_l, tpr_l, 20),
        "score_hist": {"bins": hist_bins[:-1].tolist(),
                       "good": np.histogram(obs_scored.loc[~obs_scored["default_in_horizon"], "score"], hist_bins)[0].tolist(),
                       "bad": np.histogram(obs_scored.loc[obs_scored["default_in_horizon"], "score"], hist_bins)[0].tolist()},
        "scaling": {"pdo": PDO, "base_score": BASE_SCORE, "base_odds": BASE_ODDS, "grades": [g[1] + " ≥ " + str(g[0]) for g in GRADES[:-1]]},
    }
    save_report(settings, "credit", report)
    write_table(settings, "ml.credit_scores", df[["loan_id", "customer_id", "score", "pd_9m", "grade"]])
    register(settings, "credit", final, {"features": final.selected_, "headline": f"AUC hors période {oot['roc_auc']:.3f}",
                                         "metrics": oot, "cv_auc": report["cv_auc_mean"]})
    log.info("crédit : AUC hors période %.3f (challenger GBM %.3f, note historique %.3f) · CV %.3f ± %.3f",
             oot["roc_auc"], report["challenger_gbm_oot"]["roc_auc"], report["legacy_grade_oot"]["roc_auc"],
             report["cv_auc_mean"], report["cv_auc_std"])
    return {"oot_auc": oot["roc_auc"], "cv_auc": report["cv_auc_mean"]}
