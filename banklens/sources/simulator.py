"""Simulateur des systèmes sources d'une banque de détail.

Pourquoi simuler : les données bancaires réelles sont couvertes par le secret bancaire et le RGPD. Le simulateur
reproduit la *forme* d'un SI bancaire (5 systèmes, 5 formats, défauts réels) et des *mécanismes* plausibles
(revenus → dépenses → découvert → agios ; risque latent → défaut de crédit ; réclamations → attrition ;
cartes compromises → rafales de fraude), pour que chaque étape data ait un vrai problème à résoudre.

Ce que chaque système dépose (data/sources/) :
  core_banking/customers   CSV ';' décimale ',' : photo initiale + deltas mensuels (INSERT / UPDATE) → SCD2
  core_banking/accounts    CSV : export complet mensuel des comptes
  core_banking/movements   CSV quotidien : salaires, prélèvements, virements, frais, agios
  card_processor/          JSON Lines gzip partitionné par jour : autorisations carte (doublons, retards)
  card_disputes/           CSV mensuel : contestations (étiquette fraude, connue avec retard)
  credit_system/           Parquet mensuel : prêts accordés et échéances
  crm_api/                 JSON paginé (curseur) : interactions clients
  reference_data/          CSV : référentiel commerçants
Seule source externe réelle : l'Euribor 3 mois de la BCE (data/reference/), qui fixe le taux des prêts.

Tout est déterministe pour une graine donnée.
"""
from __future__ import annotations

import gzip
import json
import shutil
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from banklens.config import Settings
from banklens.ingest.ecb import load_rates
from banklens.log import get_logger

log = get_logger("sources")

REGIONS = {
    "Île-de-France": 18.5, "Auvergne-Rhône-Alpes": 12.0, "Nouvelle-Aquitaine": 9.0, "Occitanie": 9.0,
    "Hauts-de-France": 9.0, "Grand Est": 8.3, "Provence-Alpes-Côte d'Azur": 7.8, "Pays de la Loire": 5.8,
    "Bretagne": 5.1, "Normandie": 5.0, "Bourgogne-Franche-Comté": 4.2, "Centre-Val de Loire": 3.9, "Corse": 0.5,
}
FIRST = ("Camille Lucas Léa Hugo Chloé Louis Emma Nathan Manon Jules Inès Gabriel Sarah Arthur Jade Raphaël "
         "Louise Adam Alice Paul Nina Théo Lina Tom Zoé Noah Clara Ethan Rose Mathis Fatou Mehdi Yasmine Karim "
         "Aïcha Mamadou Sofia Rayan Anaïs Julien Nathalie Philippe Isabelle Michel Sylvie Patrick Catherine "
         "Alain Martine Bernard Hery Voahangy").split()
LAST = ("Martin Bernard Thomas Petit Robert Richard Durand Dubois Moreau Laurent Simon Michel Lefebvre Leroy "
        "Roux David Bertrand Morel Fournier Girard Bonnet Dupont Lambert Fontaine Rousseau Vincent Muller "
        "Lefèvre Faure André Mercier Blanc Guérin Boyer Garnier Chevalier François Legrand Gauthier Garcia "
        "Perrin Robin Clément Morin Nicolas Henry Roussel Mathieu Gautier Masson Nguyen Diallo Benali "
        "Rakoto Andrianarisoa").split()

# catégorie : (poids, montant médian €, sigma, part commerçants étrangers, canal)
CATEGORIES = {
    "Supermarché": (30, 42, 0.65, 0.00, "POS"),
    "Restaurant": (14, 24, 0.55, 0.03, "POS"),
    "Carburant": (8, 55, 0.35, 0.02, "POS"),
    "E-commerce": (11, 45, 0.85, 0.25, "ECOM"),
    "Transport": (6, 14, 0.70, 0.04, "POS"),
    "Santé": (4, 28, 0.60, 0.00, "POS"),
    "Loisirs": (6, 30, 0.70, 0.05, "POS"),
    "Mode": (7, 55, 0.65, 0.05, "POS"),
    "Électronique": (3, 120, 0.90, 0.15, "POS"),
    "Voyage": (3, 190, 0.80, 0.45, "ECOM"),
    "Retrait DAB": (5, 60, 0.50, 0.02, "ATM"),
}
FOREIGN = ["ES", "IT", "DE", "BE", "PT", "GB", "US", "NL", "MA", "RO", "NG", "CN"]
HOUR_W = np.array([0.4, 0.2, 0.1, 0.1, 0.1, 0.3, 1, 2.5, 4, 5, 6, 7.5, 9, 8, 6, 5.5, 6, 7.5, 8, 7, 5, 3.5, 2, 1])
NIGHT_W = np.array([7, 8, 8, 7, 6, 4, 2, 1, 1, 1, 1, 1.5, 1.5, 1.5, 1, 1, 1, 1.5, 2, 2.5, 3, 4, 5, 6])


def _sig(x):
    return 1.0 / (1.0 + np.exp(-x))


def _days(d: date) -> np.datetime64:
    return np.datetime64(d, "D")


class Simulator:
    def __init__(self, s: Settings):
        self.s = s
        self.rng = np.random.default_rng(s.seed)
        self.out = s.sources
        self.start, self.end = _days(s.start), _days(s.end)
        self.months = pd.date_range(s.start, s.end, freq="MS").values.astype("datetime64[D]")
        self.M = len(self.months)
        self.month_end = np.array([(pd.Timestamp(m) + pd.offsets.MonthEnd(0)).to_datetime64() for m in self.months]
                                  ).astype("datetime64[D]")
        self.rates = load_rates(s)

    # ------------------------------------------------------------------ clients
    def customers(self):
        rng, n = self.rng, self.s.customers
        c = pd.DataFrame({"customer_id": [f"CUS{i:06d}" for i in range(1, n + 1)]})
        age = np.clip(rng.normal(45, 16, n), 18, 90).astype(int)
        c["birth_date"] = self.start - (age * 365.25 + rng.uniform(0, 365, n)).astype("timedelta64[D]")
        c["gender"] = rng.choice(["F", "M"], n)
        c["segment"] = rng.choice(["PARTICULIER", "PREMIUM", "PROFESSIONNEL"], n, p=[0.78, 0.12, 0.10])
        emp = rng.choice(["CDI", "CDD", "INDEPENDANT", "SANS_EMPLOI"], n, p=[0.70, 0.13, 0.11, 0.06])
        emp = np.where(age >= 64, "RETRAITE", emp)
        emp = np.where((age < 25) & (rng.random(n) < 0.45), "ETUDIANT", emp)
        emp = np.where(c["segment"].eq("PROFESSIONNEL") & (age < 64), "INDEPENDANT", emp)
        c["employment"] = emp
        base = pd.Series(emp).map({"CDI": 2450, "CDD": 1750, "INDEPENDANT": 2900, "RETRAITE": 1750,
                                   "ETUDIANT": 750, "SANS_EMPLOI": 1050}).values
        mult = c["segment"].map({"PARTICULIER": 1.0, "PREMIUM": 2.3, "PROFESSIONNEL": 1.35}).values
        c["income"] = np.round(base * mult * rng.lognormal(0, 0.33, n), 2)
        c["region"] = rng.choice(list(REGIONS), n, p=np.array(list(REGIONS.values())) / sum(REGIONS.values()))
        old = rng.random(n) < 0.72
        signup_old = _days(date(2012, 1, 1)) + rng.integers(0, (self.start - _days(date(2012, 1, 1))).astype(int), n)
        signup_new = self.start + rng.integers(0, (_days(date(2026, 9, 30)) - self.start).astype(int), n)
        c["signup_date"] = np.where(old, signup_old, signup_new).astype("datetime64[D]")
        yr = pd.DatetimeIndex(c["signup_date"]).year.values
        p_mobile = np.clip((yr - 2012) / 16, 0.05, 0.75)
        u = rng.random(n)
        c["acquisition_channel"] = np.where(u < p_mobile, "MOBILE", np.where(u < p_mobile + 0.25, "WEB", "AGENCE"))
        c["first_name"] = rng.choice(FIRST, n)
        c["last_name"] = rng.choice(LAST, n)
        c["email"] = [f"{f}.{ln}{i % 97}@exemple.fr".lower().replace("é", "e").replace("è", "e").replace("ï", "i")
                      .replace("ë", "e").replace("ç", "c").replace(" ", "")
                      for i, (f, ln) in enumerate(zip(c["first_name"], c["last_name"], strict=True))]
        c["phone"] = ["06" + "".join(map(str, rng.integers(0, 10, 8))) for _ in range(n)]

        # variables latentes (jamais exportées) qui pilotent les comportements
        z = rng.normal(0, 1, n) + 0.6 * np.isin(emp, ["CDD", "SANS_EMPLOI"]) + 0.35 * (age < 26) \
            - 0.35 * c["segment"].eq("PREMIUM").values
        self.risk = z
        self.digital = np.clip(rng.beta(2, 2, n) + 0.25 * (age < 35) - 0.25 * (age > 65), 0.02, 0.98)
        self.complain = rng.gamma(1.5, 0.6, n)
        self.age = age
        # attrition : réclamations, jeunesse de la relation, âge, pas de forfait premium
        tenure_new = c["signup_date"].values.astype("datetime64[D]") > self.start - np.timedelta64(365, "D")
        p_churn = _sig(-2.55 + 0.95 * (self.complain - 0.9) + 0.45 * (age < 30) - 0.8 * (c["segment"] == "PREMIUM")
                       + 0.5 * tenure_new + 0.25 * (z > 1))
        churn = rng.random(n) < p_churn
        lo = np.maximum(c["signup_date"].values.astype("datetime64[D]") + np.timedelta64(100, "D"), self.start + np.timedelta64(80, "D"))
        span = (self.end - lo).astype(int)
        churn &= span > 30
        cdate = lo + (rng.random(n) * np.maximum(span, 1)).astype("timedelta64[D]")
        self.churn_date = np.where(churn, cdate, np.datetime64("NaT")).astype("datetime64[D]")
        # cartes compromises (fraude en rafale)
        comp = rng.random(n) < 0.035
        clo = np.maximum(c["signup_date"].values.astype("datetime64[D]"), self.start) + np.timedelta64(20, "D")
        chi = np.where(churn, self.churn_date - np.timedelta64(15, "D"), self.end - np.timedelta64(3, "D"))
        cspan = (chi - clo).astype(int)
        comp &= cspan > 10
        self.comp_date = np.where(comp, clo + (rng.random(n) * np.maximum(cspan, 1)).astype("timedelta64[D]"),
                                  np.datetime64("NaT")).astype("datetime64[D]")
        self.c = c
        log.info("clients : %d (attrition simulée %.1f %%, cartes compromises %d)", n, 100 * churn.mean(), comp.sum())

    def merchants(self):
        rng, rows = self.rng, []
        mid = 0
        for cat, (w, _m, _s, pf, _ch) in CATEGORIES.items():
            k = max(25, int(w * 12))
            for j in range(k):
                mid += 1
                foreign = rng.random() < pf
                country = rng.choice(FOREIGN) if foreign else "FR"
                rows.append({"merchant_id": f"MER{mid:05d}", "merchant_name": f"{cat} {['Nord','Sud','Est','Ouest','Centre','Plus','Express','Online','Store','Market'][j % 10]} {j + 1:03d}",
                             "category": cat, "mcc": 5000 + 37 * list(CATEGORIES).index(cat) + j % 7,
                             "country": country, "high_risk": bool(foreign and cat in ("E-commerce", "Électronique", "Voyage"))})
        self.m = pd.DataFrame(rows)
        self.cat_idx = {cat: self.m.index[self.m["category"] == cat].values for cat in CATEGORIES}
        self.cat_idx_dom = {cat: self.m.index[(self.m["category"] == cat) & (self.m["country"] == "FR")].values
                            for cat in CATEGORIES}

    # ------------------------------------------------------------------ activité
    def _activity(self):
        """Intensité d'activité client × mois : 0 avant l'entrée et après le départ, déclin avant le départ."""
        su = self.c["signup_date"].values.astype("datetime64[D]")
        mid = self.months + np.timedelta64(14, "D")
        act = ((mid[None, :] >= su[:, None]) & (self.months[None, :] <= self.end)).astype(float)
        cd = self.churn_date
        has = ~np.isnat(cd)
        dleft = (cd[:, None] - mid[None, :]).astype("timedelta64[D]").astype(float)
        decline = np.clip(0.3 + dleft / 160.0, 0.45, 1.0) * self.rng.uniform(0.75, 1.15, dleft.shape)
        act = np.where(has[:, None], np.where(dleft < 0, 0.0, act * decline), act)
        return act

    def _window(self, ci, mi):
        """Bornes de jours actives pour chaque (client, mois)."""
        lo = np.maximum(self.months[mi], self.c["signup_date"].values.astype("datetime64[D]")[ci])
        hi = self.month_end[mi]
        cd = self.churn_date[ci]
        hi = np.where(~np.isnat(cd) & (cd < hi), cd, hi)
        hi = np.maximum(hi, lo)
        return lo, hi

    def cards(self):
        rng, n = self.rng, self.s.customers
        act = self._activity()
        self.act = act
        seg_l = self.c["segment"].map({"PARTICULIER": 13, "PREMIUM": 20, "PROFESSIONNEL": 22}).values
        lam = seg_l * (0.65 + 0.7 * self.digital) * np.where(self.age > 70, 0.7, 1.0)
        season = np.array([0.92, 0.9, 1.0, 1.0, 1.03, 1.02, 1.1, 1.08, 1.0, 1.0, 1.06, 1.28])
        mon = pd.DatetimeIndex(self.months).month.values - 1
        counts = rng.poisson(lam[:, None] * act * season[mon][None, :])
        ci = np.repeat(np.repeat(np.arange(n), self.M), counts.ravel())
        mi = np.repeat(np.tile(np.arange(self.M), n), counts.ravel())
        lo, hi = self._window(ci, mi)
        day = lo + (rng.random(len(ci)) * ((hi - lo).astype(int) + 1)).astype("timedelta64[D]")
        hour = rng.choice(24, len(ci), p=HOUR_W / HOUR_W.sum())
        ts = day.astype("datetime64[s]") + (hour * 3600 + rng.integers(0, 3600, len(ci))).astype("timedelta64[s]")
        # catégorie : la part du e-commerce progresse sur la période (dérive voulue, mesurée par le PSI)
        cats = list(CATEGORIES)
        cat = np.empty(len(ci), dtype=object)
        for m in range(self.M):
            sel = mi == m
            w = np.array([CATEGORIES[k][0] for k in cats], dtype=float)
            w[cats.index("E-commerce")] *= 1 + 0.9 * m / (self.M - 1)
            cat[sel] = rng.choice(cats, sel.sum(), p=w / w.sum())
        # commerçant : chaque client a ses habitudes (loi de Zipf décalée par client)
        offset = rng.integers(0, 10_000, n)
        merchant = np.empty(len(ci), dtype=np.int64)
        for k in cats:
            sel = np.where(cat == k)[0]
            pool = self.cat_idx_dom[k] if k not in ("E-commerce", "Voyage") else self.cat_idx[k]
            z = np.minimum(rng.zipf(1.7, len(sel)), 10_000)
            merchant[sel] = pool[(offset[ci[sel]] + z) % len(pool)]
        med = np.array([CATEGORIES[k][1] for k in cat])
        sig = np.array([CATEGORIES[k][2] for k in cat])
        scale = (self.c["income"].values[ci] / 2300) ** 0.45
        amount = np.round(med * scale * rng.lognormal(0, sig), 2)
        atm = cat == "Retrait DAB"
        amount[atm] = np.maximum(20, np.round(amount[atm] / 20) * 20)
        channel = np.array([CATEGORIES[k][4] for k in cat], dtype=object)
        contactless = (channel == "POS") & (amount < 50) & (rng.random(len(ci)) < 0.72)
        channel[contactless] = "CONTACTLESS"
        is_fraud = np.zeros(len(ci), bool)

        # rafales de fraude sur cartes compromises
        comp = np.where(~np.isnat(self.comp_date))[0]
        f_rows = []
        risky = self.m.index[self.m["category"].isin(["E-commerce", "Électronique", "Voyage"])].values
        risky_foreign = self.m.index[self.m["high_risk"]].values
        for i in comp:
            k = 2 + rng.poisson(4)
            start_h = rng.choice(24, p=NIGHT_W / NIGHT_W.sum())
            t0 = self.comp_date[i].astype("datetime64[s]") + np.timedelta64(int(start_h * 3600 + rng.integers(0, 3600)), "s")
            gaps = np.cumsum(rng.exponential(2.2 * 3600, k)).astype("timedelta64[s]")
            for g in gaps:
                mer = rng.choice(risky_foreign) if rng.random() < 0.68 else rng.choice(risky)
                f_rows.append((i, t0 + g, mer, round(float(rng.lognormal(np.log(240), 0.75)), 2),
                               "ECOM" if rng.random() < 0.75 else "POS"))
        # fraudes isolées (carte non présente)
        iso = rng.random(len(ci)) < 0.0003
        is_fraud[iso] = True
        amount[iso] = np.round(amount[iso] * rng.uniform(2, 6, iso.sum()) + 40, 2)
        channel[iso] = "ECOM"
        if f_rows:
            fr = pd.DataFrame(f_rows, columns=["ci", "ts", "mer", "amount", "channel"])
            ci = np.concatenate([ci, fr["ci"].values])
            ts = np.concatenate([ts, fr["ts"].values.astype("datetime64[s]")])
            merchant = np.concatenate([merchant, fr["mer"].values])
            amount = np.concatenate([amount, fr["amount"].values])
            channel = np.concatenate([channel, fr["channel"].values])
            is_fraud = np.concatenate([is_fraud, np.ones(len(fr), bool)])
        status = np.where(rng.random(len(ci)) < 0.012, "DECLINED", "APPROVED")
        status = np.where(is_fraud & (rng.random(len(ci)) < 0.12), "DECLINED", status)
        order = np.argsort(ts, kind="stable")
        t = pd.DataFrame({
            "ci": ci[order], "event_ts": ts[order], "merchant_idx": merchant[order], "amount": amount[order],
            "channel": channel[order], "status": status[order], "is_fraud": is_fraud[order],
        })
        t = t[(t["event_ts"] < (self.end + np.timedelta64(1, "D")).astype("datetime64[s]"))].reset_index(drop=True)
        t["event_id"] = [f"EVT{x:09d}" for x in range(1, len(t) + 1)]
        t["merchant_id"] = self.m["merchant_id"].values[t["merchant_idx"]]
        t["terminal_country"] = self.m["country"].values[t["merchant_idx"]]
        t["entry_mode"] = t["channel"].map({"ECOM": "CNP", "CONTACTLESS": "NFC", "POS": "CHIP", "ATM": "CHIP"})
        self.t = t
        log.info("autorisations carte : %d (fraude %.3f %%)", len(t), 100 * t["is_fraud"].mean())

    # ------------------------------------------------------------------ comptes & mouvements
    def accounts(self):
        rng, c = self.rng, self.c
        n = len(c)
        rows = []
        inc = c["income"].values
        for prod, p in (("COURANT", 1.0), ("LIVRET_A", 0.55), ("PEL", 0.18), ("ASSURANCE_VIE", 0.10)):
            pr = np.full(n, p)
            if prod == "ASSURANCE_VIE":
                pr = np.where(c["segment"] == "PREMIUM", 0.5, p)
            has = rng.random(n) < pr
            for i in np.where(has)[0]:
                rows.append((i, prod))
        a = pd.DataFrame(rows, columns=["ci", "product_type"]).sort_values(["ci", "product_type"]).reset_index(drop=True)
        su = c["signup_date"].values.astype("datetime64[D]")[a["ci"]]
        extra = (rng.exponential(400, len(a)) * (a["product_type"] != "COURANT")).astype("timedelta64[D]")
        a["opened_at"] = su + extra
        a.loc[a["product_type"] == "COURANT", "opened_at"] = su[a["product_type"] == "COURANT"]
        cd = self.churn_date[a["ci"]]
        a["closed_at"] = cd
        a = a[(np.isnat(cd) | (a["opened_at"].values < cd)) & (a["opened_at"].values <= self.end)].reset_index(drop=True)
        a["account_id"] = [f"ACC{x:07d}" for x in range(1, len(a) + 1)]
        i = a["ci"].values
        base = {"COURANT": 0.9, "LIVRET_A": 3.2, "PEL": 5.5, "ASSURANCE_VIE": 14.0}
        a["opening_balance"] = np.round(inc[i] * a["product_type"].map(base).values * rng.lognormal(0, 0.6, len(a)), 2)
        new = (a["opened_at"].values > self.start) & (a["product_type"] != "COURANT").values
        first_dep = a["product_type"].map({"LIVRET_A": 150, "PEL": 225, "ASSURANCE_VIE": 1500}).fillna(0).values
        a.loc[new, "opening_balance"] = np.round(first_dep[new] * rng.uniform(1, 3, new.sum()), 2)
        a["overdraft_limit"] = np.where(a["product_type"] == "COURANT",
                                        np.select([inc[i] > 4000, inc[i] > 2000, inc[i] > 1000], [1500, 800, 400], 150), 0)
        a["opening_balance_date"] = np.maximum(a["opened_at"].values, self.start)
        a["iban"] = ["FR76 3000 " + f"{rng.integers(1000, 9999)} **** **** {rng.integers(100, 999)}" for _ in range(len(a))]
        self.a = a
        cur = a[a["product_type"] == "COURANT"].set_index("ci")
        self.cur_acc = cur["account_id"].reindex(range(n)).values
        self.card_id = np.array([f"CRD{x:07d}" for x in range(1, n + 1)])
        log.info("comptes : %d", len(a))

    def movements(self):
        """Mouvements du compte courant, mois par mois, avec un solde suivi pour calculer les agios."""
        rng, c, n = self.rng, self.c, self.s.customers
        emp, inc, z = c["employment"].values, c["income"].values, self.risk
        lv = self.a[self.a["product_type"] == "LIVRET_A"].set_index("ci").reindex(range(n))
        livret = lv["account_id"].values
        livret_open = lv["opened_at"].values.astype("datetime64[D]")
        livret_bal = lv["opening_balance"].fillna(0).values.copy()
        cur_rows = self.a[self.a["product_type"] == "COURANT"].set_index("ci")
        bal = cur_rows["opening_balance"].reindex(range(n)).fillna(0).values.copy()
        buffer = inc * np.clip(1.1 - 0.5 * z, -0.45, 2.6)
        renter = rng.random(n) < 0.55
        rent = np.round(inc * rng.uniform(0.22, 0.33, n), 2)
        card_ok = self.t[self.t["status"] == "APPROVED"]
        card_mi = np.searchsorted(self.months, card_ok["event_ts"].values.astype("datetime64[D]"), side="right") - 1
        card_spend = np.zeros((n, self.M))
        np.add.at(card_spend, (card_ok["ci"].values, card_mi), card_ok["amount"].values)
        loan_pay = getattr(self, "loan_paid", np.zeros((n, self.M)))
        rows = []
        su = c["signup_date"].values.astype("datetime64[D]")
        cd = self.churn_date

        def add(mask, m, day, amount, direction, mtype, label, acc=None):
            idx = np.where(mask)[0]
            if not len(idx):
                return
            dd = np.minimum(self.months[m] + np.asarray(day if np.ndim(day) else np.full(n, day))[idx].astype("timedelta64[D]"),
                            self.month_end[m])
            accs = (self.cur_acc if acc is None else acc)[idx]
            rows.append(pd.DataFrame({"account_id": accs, "booking_date": dd, "amount": np.round(np.asarray(amount)[idx], 2),
                                      "direction": direction, "movement_type": mtype, "label": label}))

        agios_due = np.zeros(n)
        for m in range(self.M):
            ms, me = self.months[m], self.month_end[m]
            active = (su <= me) & (np.isnat(cd) | (cd > ms))
            full = active & (su < ms) & (np.isnat(cd) | (cd > me))
            inflow = np.zeros(n)
            outflow = card_spend[:, m] + loan_pay[:, m]
            # revenus
            sal_ok = full & np.isin(emp, ["CDI", "CDD", "INDEPENDANT", "RETRAITE", "SANS_EMPLOI"])
            sal_ok &= ~((emp == "CDD") & (rng.random(n) < 0.15))
            noise = np.where(emp == "INDEPENDANT", rng.lognormal(0, 0.35, n), rng.normal(1, 0.02, n))
            sal = inc * noise
            day = np.select([emp == "RETRAITE", emp == "SANS_EMPLOI", emp == "INDEPENDANT"], [8, 4, rng.integers(3, 26, n)],
                            np.clip(rng.normal(27, 1, n), 24, 27).astype(int))
            label = np.select([emp == "RETRAITE", emp == "SANS_EMPLOI"], ["PENSION CNAV", "ALLOCATION FRANCE TRAVAIL"], "SALAIRE")
            for lab in np.unique(label[sal_ok]):
                mk = sal_ok & (label == lab)
                add(mk, m, day, sal, "C", "SALAIRE" if lab == "SALAIRE" else "PENSION_ALLOCATION", lab)
            inflow += np.where(sal_ok, sal, 0)
            stu = full & (emp == "ETUDIANT")
            add(stu, m, 2, inc, "C", "VIREMENT_RECU", "VIR FAMILLE")
            inflow += np.where(stu, inc, 0)
            # charges fixes
            pr = full & renter
            add(pr, m, 5, rent, "D", "PRELEVEMENT", "LOYER SCI")
            energy = np.round(45 + inc * 0.025 * (1.6 if pd.Timestamp(ms).month in (1, 2, 12) else 1.0), 2)
            add(full, m, 9, energy, "D", "PRELEVEMENT", "ENERGIE")
            add(full, m, 12, np.full(n, 34.99), "D", "PRELEVEMENT", "TELECOM")
            add(full, m, 15, np.round(38 + inc * 0.008, 2), "D", "PRELEVEMENT", "ASSURANCE")
            outflow += np.where(pr, rent, 0) + np.where(full, energy + 34.99 + 38 + inc * 0.008, 0)
            fee = c["segment"].map({"PARTICULIER": 2.0, "PREMIUM": 14.9, "PROFESSIONNEL": 24.0}).values
            add(active, m, 0, fee, "D", "FRAIS", "FRAIS TENUE DE COMPTE")
            add(active & (agios_due > 0), m, 0, agios_due, "D", "AGIOS", "AGIOS DECOUVERT")
            outflow += np.where(active, fee, 0) + np.where(active, agios_due, 0)
            # épargne programmée
            lv_open = ~pd.isna(livret) & (livret_open <= ms)
            sv = full & lv_open & (z < 0.8) & (rng.random(n) < 0.6)
            amt_sv = np.round(inc * 0.05, 0)
            add(sv, m, 3, amt_sv, "D", "VIREMENT_EPARGNE", "VIR LIVRET A")
            add(sv, m, 3, amt_sv, "C", "VIREMENT_EPARGNE", "VIR DEPUIS COMPTE COURANT", acc=livret)
            outflow += np.where(sv, amt_sv, 0)
            livret_bal += np.where(sv, amt_sv, 0)
            # retraits d'épargne (projets, imprévus)
            wd = full & lv_open & (livret_bal > 300) & (rng.random(n) < 0.11)
            amt_wd = np.round(np.minimum(livret_bal * rng.uniform(0.2, 0.6, n), inc * rng.uniform(0.5, 2.0, n)), 2)
            add(wd, m, 18, amt_wd, "D", "VIREMENT_EPARGNE", "VIR VERS COMPTE COURANT", acc=livret)
            add(wd, m, 18, amt_wd, "C", "VIREMENT_EPARGNE", "VIR DEPUIS LIVRET A")
            inflow += np.where(wd, amt_wd, 0)
            livret_bal -= np.where(wd, amt_wd, 0)
            # virements divers reçus / émis
            vr = active & (rng.random(n) < 0.35)
            amt_vr = np.round(rng.lognormal(np.log(120), 0.8, n), 2)
            add(vr, m, rng.integers(0, 27, n), amt_vr, "C", "VIREMENT_RECU", "VIR RECU")
            inflow += np.where(vr, amt_vr, 0)
            # transfert vers l'extérieur : ramène le solde vers un niveau propre au client (risque élevé → découvert)
            proj = bal + inflow - outflow
            # retour vers l'équilibre : un client trop à découvert reçoit des fonds (épargne externe, proches…)
            gap = buffer - 0.25 * inc - proj
            helped = full & (gap > 0)
            amt_help = np.round(np.maximum(gap, 0) * rng.uniform(0.5, 0.95, n) + 0.3 * inc, 2)
            add(helped, m, 21, amt_help, "C", "VIREMENT_RECU", "VIR RECU EXTERNE")
            proj = proj + np.where(helped, amt_help, 0)
            out = np.maximum(0, proj - buffer) * rng.uniform(0.55, 1.0, n)
            out = np.where(full, np.round(out, 2), 0)
            add(out > 1, m, 16, out, "D", "VIREMENT_EMIS", "VIR VERS COMPTE EXTERNE")
            bal = proj - out
            # clôture : le solde part, comptes fermés
            closing = ~np.isnat(cd) & (cd >= ms) & (cd <= me)
            if closing.any():
                dayc = (cd - ms).astype(int)
                pos = closing & (bal > 0)
                add(pos, m, dayc, bal, "D", "VIREMENT_EMIS", "CLOTURE COMPTE")
                neg = closing & (bal < 0)
                add(neg, m, dayc, -bal, "C", "VIREMENT_RECU", "REGULARISATION CLOTURE")
                bal = np.where(closing, 0, bal)
            agios_due = np.where(bal < 0, np.round(-bal * 0.16 / 12 + 6.5, 2), 0)
            agios_due = np.where(np.isnat(cd) | (cd > me + np.timedelta64(1, "D")), agios_due, 0)
        mv = pd.concat(rows, ignore_index=True)
        mv = mv[mv["amount"] > 0].sort_values(["booking_date", "account_id"], kind="stable").reset_index(drop=True)
        mv["movement_id"] = [f"MVT{x:09d}" for x in range(1, len(mv) + 1)]
        mv["value_date"] = mv["booking_date"] + np.where(mv["movement_type"] == "VIREMENT_RECU", 1, 0).astype("timedelta64[D]")
        self.mv = mv
        log.info("mouvements compte : %d", len(mv))

    # ------------------------------------------------------------------ crédit
    def loans(self):
        rng, c, n = self.rng, self.c, self.s.customers
        su, cd = c["signup_date"].values.astype("datetime64[D]"), self.churn_date
        idx_parts, orig_parts = [], []
        # encours antérieur (2023 → mars 2025) puis production observée (avril 2025 → mai 2026)
        for lo, hi, p0 in ((date(2023, 1, 1), date(2025, 3, 31), 0.30), (date(2025, 4, 1), date(2026, 5, 31), 0.52)):
            lo_d, hi_d = _days(lo), _days(hi)
            orig = lo_d + rng.integers(0, (hi_d - lo_d).astype(int), n).astype("timedelta64[D]")
            ok = (su < orig - np.timedelta64(120, "D")) & (np.isnat(cd) | (cd > orig + np.timedelta64(30, "D")))
            ok &= (self.age >= 22) & (self.age <= 70) & (c["employment"].values != "ETUDIANT")
            p = p0 * np.where(c["employment"].values == "SANS_EMPLOI", 0.25, 1.0)
            take = np.where(ok & (rng.random(n) < p))[0]
            idx_parts.append(take)
            orig_parts.append(orig[take])
        idx = np.concatenate(idx_parts)
        orig_sel = np.concatenate(orig_parts)
        inc = c["income"].values[idx]
        age = self.age[idx]
        u = rng.random(len(idx))
        prod = np.where((inc > 2600) & (age < 55) & (u < 0.22), "IMMOBILIER", np.where(u < 0.55, "AUTO", "CONSOMMATION"))
        term = np.select([prod == "IMMOBILIER", prod == "AUTO"],
                         [rng.choice([180, 240, 300], len(idx)), rng.choice([36, 48, 60, 72], len(idx))],
                         rng.choice([12, 24, 36, 48, 60], len(idx)))
        principal = np.select([prod == "IMMOBILIER", prod == "AUTO"],
                              [inc * 12 * rng.uniform(3.2, 6.0, len(idx)), rng.lognormal(np.log(17000), 0.4, len(idx))],
                              rng.lognormal(np.log(7500), 0.6, len(idx)))
        principal = np.round(np.clip(principal, 1500, 450_000), -2)
        om = pd.DatetimeIndex(orig_sel).strftime("%Y-%m")
        eur = np.array([self.rates.get(x, 2.5) for x in om]) / 100
        legacy = np.clip(np.round(2 + 0.7 * self.risk[idx] + rng.normal(0, 1.2, len(idx))), 0, 4).astype(int)  # note historique, bruitée
        spread = pd.Series(prod).map({"IMMOBILIER": 0.009, "AUTO": 0.021, "CONSOMMATION": 0.033}).values
        rate = np.round(eur + spread + 0.003 * legacy, 4)
        r = rate / 12
        pay = principal * r / (1 - (1 + r) ** (-term))
        cap = np.where(prod == "IMMOBILIER", 0.36, 0.22) * inc
        scale = np.minimum(1, cap / pay)
        principal = np.round(principal * scale, -1)
        pay = np.round(principal * r / (1 - (1 + r) ** (-term)), 2)
        dti = pay / inc
        emp = c["employment"].values[idx]
        unstable = np.isin(emp, ["CDD", "SANS_EMPLOI"]).astype(float)
        indep = (emp == "INDEPENDANT").astype(float)
        logit = 1.25 * self.risk[idx] + 5.0 * dti + 0.6 * unstable + 0.35 * indep + 0.4 * (age < 28) \
            + 0.25 * (prod == "CONSOMMATION") + rng.logistic(0, 0.6, len(idx)) * 0.0
        # intercept calé pour ~11 % de défauts à 12 mois
        b0 = -4.0
        for _ in range(60):
            m = _sig(b0 + logit).mean()  # noqa: F841
            b0 += (0.12 - m) * 4
        pd12 = _sig(b0 + logit)
        default = rng.random(len(idx)) < pd12
        d_start = np.where(default, rng.integers(2, 10, len(idx)), 999)
        cure = default & (rng.random(len(idx)) < 0.12)
        L = pd.DataFrame({"ci": idx, "customer_id": c["customer_id"].values[idx],
                          "loan_id": [f"LN{x:06d}" for x in range(1, len(idx) + 1)], "product": prod,
                          "principal": principal, "annual_rate_pct": np.round(rate * 100, 3), "term_months": term,
                          "monthly_payment": pay, "origination_date": orig_sel,
                          "declared_income": np.round(inc * rng.normal(1.04, 0.06, len(idx)), -1),
                          "employment_at_application": emp, "legacy_grade": np.array(list("ABCDE"))[legacy],
                          "purpose": np.where(prod == "IMMOBILIER", "RESIDENCE_PRINCIPALE",
                                              np.where(prod == "AUTO", "VEHICULE", rng.choice(["TRAVAUX", "EQUIPEMENT", "PERSONNEL", "REGROUPEMENT"], len(idx))))})
        pays = []
        paid_m = np.zeros((n, self.M))
        for k, row in enumerate(L.itertuples()):
            first_due = pd.Timestamp(row.origination_date) + pd.offsets.MonthBegin(1) + pd.Timedelta(days=4)
            late_p = 0.03 + 0.05 * _sig(self.risk[row.ci])
            for inst in range(1, row.term_months + 1):
                due = first_due + pd.DateOffset(months=inst - 1)
                if due > pd.Timestamp(self.s.end):
                    break
                missed = inst >= d_start[k] and not (cure[k] and inst >= d_start[k] + 2)
                if missed:
                    pays.append((row.loan_id, inst, due, row.monthly_payment, 0.0, None))
                    continue
                delay = int(rng.integers(5, 28)) if rng.random() < late_p else 0
                pdate = due + pd.Timedelta(days=delay)
                pays.append((row.loan_id, inst, due, row.monthly_payment,
                             row.monthly_payment * (2 if cure[k] and inst == d_start[k] + 2 else 1), pdate))
                mm = (pdate.year - self.s.start.year) * 12 + pdate.month - 1
                if 0 <= mm < self.M:
                    paid_m[row.ci, mm] += row.monthly_payment
        self.lp = pd.DataFrame(pays, columns=["loan_id", "installment_no", "due_date", "amount_due", "amount_paid", "paid_date"])
        self.loan_paid = paid_m
        self.L = L
        log.info("prêts : %d (défaut simulé %.1f %%), échéances : %d", len(L), 100 * default.mean(), len(self.lp))

    # ------------------------------------------------------------------ CRM
    def crm(self):
        rng, n = self.rng, self.s.customers
        mid = self.months + np.timedelta64(14, "D")
        dleft = (self.churn_date[:, None] - mid[None, :]).astype("timedelta64[D]").astype(float)
        pre_churn = (dleft > 0) & (dleft < 120)
        lam = 0.22 * (0.4 + self.complain[:, None]) * (self.act > 0) * np.where(pre_churn, 2.6, 1.0)
        counts = rng.poisson(lam)
        ci = np.repeat(np.repeat(np.arange(n), self.M), counts.ravel())
        mi = np.repeat(np.tile(np.arange(self.M), n), counts.ravel())
        lo, hi = self._window(ci, mi)
        ts = (lo + (rng.random(len(ci)) * ((hi - lo).astype(int) + 1)).astype("timedelta64[D]")).astype("datetime64[s]") \
            + rng.integers(8 * 3600, 19 * 3600, len(ci)).astype("timedelta64[s]")
        pc = pre_churn[ci, mi]
        p_rec = np.where(pc, 0.55, 0.22)
        u = rng.random(len(ci))
        typ = np.where(u < p_rec, "RECLAMATION", np.where(u < p_rec + 0.45, "DEMANDE_INFO", "CONSEIL"))
        topic = np.where(typ == "RECLAMATION", rng.choice(["FRAIS", "DELAI_VIREMENT", "APPLI_MOBILE", "CONSEILLER", "CARTE"], len(ci)),
                         rng.choice(["EPARGNE", "CREDIT", "ASSURANCE", "COMPTE", "CARTE"], len(ci)))
        # incidents carte après compromission
        comp = np.where(~np.isnat(self.comp_date))[0]
        ci = np.concatenate([ci, comp])
        ts = np.concatenate([ts, (self.comp_date[comp] + np.timedelta64(2, "D")).astype("datetime64[s]") + np.timedelta64(10 * 3600, "s")])
        typ = np.concatenate([typ, np.full(len(comp), "INCIDENT_CARTE")])
        topic = np.concatenate([topic, np.full(len(comp), "OPPOSITION_CARTE")])
        pc = np.concatenate([pc, np.zeros(len(comp), bool)])
        sat_mu = np.where(typ == "RECLAMATION", 2.3, 3.9) - np.where(pc, 0.7, 0)
        sat = np.clip(np.round(rng.normal(sat_mu, 0.9)), 1, 5)
        dig = self.digital[ci]
        ch = np.where(rng.random(len(ci)) < dig, rng.choice(["APP", "EMAIL"], len(ci), p=[0.7, 0.3]),
                      rng.choice(["TELEPHONE", "AGENCE"], len(ci)))
        crm = pd.DataFrame({"customer_id": self.c["customer_id"].values[ci], "created_at": ts, "channel": ch,
                            "interaction_type": typ, "topic": topic,
                            "satisfaction": np.where(rng.random(len(ci)) < 0.4, np.nan, sat),
                            "resolved": rng.random(len(ci)) < np.where(typ == "RECLAMATION", 0.72, 0.95),
                            "handle_time_min": np.round(rng.gamma(2, 6, len(ci)), 1)})
        crm = crm[crm["created_at"] < (self.end + np.timedelta64(1, "D")).astype("datetime64[s]")]
        crm = crm.sort_values("created_at").reset_index(drop=True)
        crm["interaction_id"] = [f"INT{x:08d}" for x in range(1, len(crm) + 1)]
        self.crm_df = crm
        log.info("interactions CRM : %d", len(crm))

    # ------------------------------------------------------------------ écriture (formats des systèmes sources)
    def write(self):
        rng = self.rng
        if self.out.exists():
            shutil.rmtree(self.out)
        o = self.out
        # référentiel commerçants
        (o / "reference_data").mkdir(parents=True)
        self.m.to_csv(o / "reference_data" / "merchants.csv", index=False)

        # clients : photo initiale + deltas mensuels, export « à la française » et sale
        cb = o / "core_banking" / "customers"
        cb.mkdir(parents=True)
        c = self.c.copy()
        c["income"] = c["income"].astype(object)

        def dirty(df):
            df = df.copy()
            k = len(df)
            fr = lambda v: f"{v:,.2f}".replace(",", " ").replace(".", ",")  # noqa: E731
            df["income"] = [fr(v) if rng.random() > 0.015 else "" for v in df["income"].astype(float)]
            df["birth_date"] = [pd.Timestamp(d).strftime("%d/%m/%Y" if rng.random() < 0.7 else "%Y-%m-%d") for d in df["birth_date"]]
            reg = df["region"].values.copy()
            v = rng.random(k)
            reg = np.where(v < 0.04, [r.lower() for r in reg], reg)
            reg = np.where((v >= 0.04) & (v < 0.07), [f"  {r} " for r in reg], reg)
            df["region"] = reg
            df["email"] = [e.upper() if rng.random() < 0.05 else e for e in df["email"]]
            return df

        cols = ["customer_id", "first_name", "last_name", "email", "phone", "birth_date", "gender", "region", "segment",
                "employment", "income", "signup_date", "acquisition_channel"]
        snap = c[c["signup_date"] < self.start][cols]
        snap = dirty(snap)
        dup = snap.sample(frac=0.006, random_state=1)
        bad = snap.sample(n=max(1, len(snap) // 1500), random_state=2).copy()
        bad["birth_date"] = "31/12/2031"  # date impossible → quarantaine
        bad["customer_id"] = [f"CUS9{x:05d}" for x in range(len(bad))]
        snap = pd.concat([snap, dup, bad]).assign(op="INSERT", extracted_at=str(self.s.start))
        snap.to_csv(cb / f"customers_snapshot_{self.s.start:%Y%m%d}.csv", sep=";", index=False)
        state = c.set_index("customer_id")
        for m in range(self.M):
            ms, me = self.months[m], self.month_end[m]
            new = c[(c["signup_date"] >= ms) & (c["signup_date"] <= me)][cols]
            act_ids = c[(c["signup_date"] < ms) & (np.isnat(self.churn_date) | (self.churn_date > me))]["customer_id"].values
            upd_parts = []
            if len(act_ids):
                mv = rng.choice(act_ids, max(1, int(0.006 * len(act_ids))), replace=False)
                state.loc[mv, "region"] = rng.choice(list(REGIONS), len(mv))
                upd_parts.append(mv)
                pool = state.loc[act_ids]
                cand = pool.index[(pool["segment"] == "PARTICULIER") & (pool["income"] > 2600)].values
                if len(cand):
                    up = rng.choice(cand, min(len(cand), max(1, int(0.003 * len(act_ids)))), replace=False)
                    state.loc[up, "segment"] = "PREMIUM"
                    state.loc[up, "income"] = (state.loc[up, "income"] * 1.12).round(2)
                    upd_parts.append(up)
            upd_ids = np.unique(np.concatenate(upd_parts)) if upd_parts else []
            upd = state.loc[upd_ids].reset_index()[cols] if len(upd_ids) else pd.DataFrame(columns=cols)
            d = pd.concat([new.assign(op="INSERT"), upd.assign(op="UPDATE")])
            d = dirty(d).assign(extracted_at=str(pd.Timestamp(me).date()))
            d.to_csv(cb / f"customers_delta_{pd.Timestamp(ms):%Y%m}.csv", sep=";", index=False)

        # comptes : export complet mensuel
        ab = o / "core_banking" / "accounts"
        ab.mkdir(parents=True)
        a = self.a.copy()
        a["customer_id"] = self.c["customer_id"].values[a["ci"]]
        a["card_id"] = np.where(a["product_type"] == "COURANT", self.card_id[a["ci"]], "")
        for m in range(self.M):
            me = self.month_end[m]
            snap_a = a[a["opened_at"] <= me].copy()
            closed = ~np.isnat(snap_a["closed_at"].values) & (snap_a["closed_at"].values <= me)
            snap_a["status"] = np.where(closed, "CLOTURE", "ACTIF")
            snap_a["closed_at"] = np.where(closed, snap_a["closed_at"].astype(str), "")
            snap_a["opening_balance"] = snap_a["opening_balance"].map(lambda v: f"{v:.2f}".replace(".", ","))
            snap_a[["account_id", "customer_id", "product_type", "iban", "card_id", "opened_at", "closed_at", "status",
                    "overdraft_limit", "opening_balance", "opening_balance_date"]].to_csv(
                ab / f"accounts_{pd.Timestamp(me):%Y%m%d}.csv", sep=";", index=False)

        # mouvements : un fichier par jour ouvré (CSV ; décimale ,)
        mb = o / "core_banking" / "movements"
        mb.mkdir(parents=True)
        mv = self.mv.copy()
        mv["amount"] = mv["amount"].map(lambda v: f"{v:.2f}".replace(".", ","))
        mv["currency"] = "EUR"
        for d, g in mv.groupby("booking_date"):
            g[["movement_id", "account_id", "booking_date", "value_date", "amount", "currency", "direction",
               "movement_type", "label"]].to_csv(mb / f"movements_{pd.Timestamp(d):%Y%m%d}.csv", sep=";", index=False)

        # autorisations carte : JSON Lines gzip partitionné par jour, avec doublons et arrivées tardives
        t = self.t.copy()
        t["card_id"] = self.card_id[t["ci"]]
        t["account_id"] = self.cur_acc[t["ci"]]
        t["currency"] = np.where(rng.random(len(t)) < 0.002, "eur", "EUR")
        amt = t["amount"].astype(object)
        amt[rng.random(len(t)) < 0.0008] = None  # montant manquant → quarantaine
        t["amount"] = amt
        t["file_day"] = t["event_ts"].values.astype("datetime64[D]")
        late = rng.random(len(t)) < 0.007
        t.loc[late, "file_day"] = t.loc[late, "file_day"] + pd.to_timedelta(rng.integers(1, 4, late.sum()), unit="D")
        dups = t.sample(frac=0.003, random_state=3).copy()
        dups["file_day"] = dups["file_day"] + pd.Timedelta(days=1)
        t = pd.concat([t, dups])
        t = t[t["file_day"] <= pd.Timestamp(self.s.end)]
        t["event_ts"] = pd.to_datetime(t["event_ts"]).dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        keep = ["event_id", "event_ts", "card_id", "account_id", "merchant_id", "amount", "currency", "channel",
                "entry_mode", "terminal_country", "status"]
        for d, g in t.groupby("file_day"):
            p = o / "card_processor" / f"{pd.Timestamp(d):%Y/%m/%d}"
            p.mkdir(parents=True)
            with gzip.open(p / "authorizations.jsonl.gz", "wt", encoding="utf-8") as f:
                for rec in g[keep].to_dict("records"):
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")

        # contestations : étiquette fraude connue avec retard (et pas toujours)
        db = o / "card_disputes"
        db.mkdir(parents=True)
        f = self.t[self.t["is_fraud"]].copy()
        f = f[rng.random(len(f)) < 0.9]
        f["reported_at"] = f["event_ts"] + pd.to_timedelta(1 + rng.gamma(2, 4.5, len(f)), unit="D")
        f["reason"] = np.where(f["channel"] == "ECOM", "FRAUDE_CNP",
                               np.where(f["terminal_country"] != "FR", "CONTREFACON", "PERTE_VOL"))
        lit = self.t[~self.t["is_fraud"]].sample(frac=0.0003, random_state=4).copy()
        lit["reported_at"] = lit["event_ts"] + pd.to_timedelta(rng.integers(3, 40, len(lit)), unit="D")
        lit["reason"] = "LITIGE_COMMERCIAL"
        dsp = pd.concat([f, lit])
        dsp = dsp[dsp["reported_at"] <= pd.Timestamp(self.s.end) + pd.Timedelta(days=1)]
        dsp["dispute_id"] = [f"DSP{x:07d}" for x in range(1, len(dsp) + 1)]
        dsp["disputed_amount"] = dsp["amount"]
        for mth, g in dsp.groupby(dsp["reported_at"].dt.to_period("M")):
            g.assign(reported_at=g["reported_at"].dt.strftime("%Y-%m-%d %H:%M:%S"))[
                ["dispute_id", "event_id", "reported_at", "reason", "disputed_amount"]].to_csv(
                db / f"disputes_{mth.strftime('%Y%m')}.csv", index=False)

        # crédit : Parquet mensuel
        cr = o / "credit_system"
        (cr / "loans").mkdir(parents=True)
        (cr / "payments").mkdir(parents=True)
        L = self.L.drop(columns=["ci"])
        for mth, g in L.groupby(pd.to_datetime(L["origination_date"]).dt.to_period("M")):
            g.to_parquet(cr / "loans" / f"loans_{mth.strftime('%Y%m')}.parquet", index=False)
        lp = self.lp
        for mth, g in lp.groupby(lp["due_date"].dt.to_period("M")):
            g.to_parquet(cr / "payments" / f"payments_{mth.strftime('%Y%m')}.parquet", index=False)

        # CRM : réponses d'API paginées (curseur), une collection par mois
        crm = self.crm_df.copy()
        crm["created_at"] = crm["created_at"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        crm["satisfaction"] = crm["satisfaction"].astype(object).where(crm["satisfaction"].notna(), None)
        for mth, g in crm.groupby(crm["created_at"].str[:7]):
            p = o / "crm_api" / mth
            p.mkdir(parents=True)
            recs = g.to_dict("records")
            pages = [recs[i:i + 500] for i in range(0, len(recs), 500)] or [[]]
            for k, page in enumerate(pages, 1):
                body = {"data": page, "page": k, "next_cursor": f"page_{k + 1:03d}" if k < len(pages) else None}
                (p / f"page_{k:03d}.json").write_text(json.dumps(body, ensure_ascii=False, default=str))
        log.info("sources écrites dans %s", o)


def simulate(settings: Settings) -> dict:
    s = Simulator(settings)
    s.customers()
    s.merchants()
    s.cards()
    s.accounts()
    s.loans()
    s.movements()
    s.crm()
    s.write()
    return {"customers": len(s.c), "card_events": len(s.t), "movements": len(s.mv), "loans": len(s.L),
            "crm": len(s.crm_df), "fraud_rate_pct": round(100 * float(s.t["is_fraud"].mean()), 3)}


def file_day(path: Path) -> date | None:
    """Date logique d'un fichier source (pour simuler une arrivée progressive dans la zone d'atterrissage)."""
    import re
    s = path.as_posix()
    m = re.search(r"(\d{4})/(\d{2})/(\d{2})/", s) or re.search(r"_(\d{4})(\d{2})(\d{2})\.", s)
    if m:
        return date(int(m[1]), int(m[2]), int(m[3]))
    m = re.search(r"_(\d{4})(\d{2})\.", s) or re.search(r"crm_api/(\d{4})-(\d{2})/", s)
    if m:
        y, mo = int(m[1]), int(m[2])
        return (date(y + (mo == 12), mo % 12 + 1, 1) - timedelta(days=1))
    return None
