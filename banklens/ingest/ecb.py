"""Source externe réelle : Euribor 3 mois (moyenne mensuelle) via l'API publique de la BCE.

Le fichier est mis en cache dans data/reference/ : si l'API ne répond pas, le pipeline continue sur le cache
(et le signale), pour qu'une panne externe ne bloque pas toute la chaîne.
"""
from __future__ import annotations

import csv
import io
import urllib.request

from banklens.config import Settings
from banklens.log import get_logger

log = get_logger("ingest.ecb")
URL = ("https://data-api.ecb.europa.eu/service/data/FM/M.U2.EUR.RT.MM.EURIBOR3MD_.HSTA"
       "?startPeriod=2023-01&format=csvdata")
FILE = "ecb_euribor_3m.csv"


def fetch(settings: Settings, timeout: int = 30) -> dict:
    target = settings.reference / FILE
    settings.reference.mkdir(parents=True, exist_ok=True)
    try:
        req = urllib.request.Request(URL, headers={"User-Agent": "banklens-pipeline/2.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            text = r.read().decode("utf-8")
        rows = [(x["TIME_PERIOD"], x["OBS_VALUE"]) for x in csv.DictReader(io.StringIO(text)) if x["OBS_VALUE"]]
        if len(rows) < 12:
            raise ValueError(f"réponse BCE trop courte ({len(rows)} lignes)")
        with target.open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["period", "euribor_3m_pct"])
            w.writerows(rows)
        log.info("Euribor 3M BCE : %d mois (dernier %s = %s %%)", len(rows), rows[-1][0], rows[-1][1])
        return {"status": "api", "rows": len(rows), "last_period": rows[-1][0]}
    except Exception as exc:  # noqa: BLE001 - toute panne réseau bascule sur le cache
        if not target.exists():
            raise RuntimeError(f"API BCE injoignable et aucun cache : {exc}") from exc
        log.warning("API BCE injoignable (%s) : utilisation du cache %s", exc, target.name)
        return {"status": "cache", "rows": sum(1 for _ in target.open()) - 1}


def load_rates(settings: Settings) -> dict[str, float]:
    with (settings.reference / FILE).open() as f:
        return {r["period"]: float(r["euribor_3m_pct"]) for r in csv.DictReader(f)}
