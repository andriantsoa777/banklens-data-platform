"""Chemins et paramètres partagés. Tout est relatif à BANKLENS_HOME (racine du dépôt par défaut)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    home: Path
    customers: int
    seed: int
    start: date = date(2025, 1, 1)
    end: date = date(2026, 11, 30)

    @property
    def sources(self) -> Path:  # systèmes sources simulés (ce que la banque produit)
        return self.home / "data" / "sources"

    @property
    def landing(self) -> Path:  # zone d'atterrissage (dépôt SFTP / objet)
        return self.home / "data" / "landing"

    @property
    def quarantine(self) -> Path:
        return self.home / "data" / "quarantine"

    @property
    def reference(self) -> Path:  # référentiels versionnés (BCE en cache)
        return self.home / "data" / "reference"

    @property
    def warehouse(self) -> Path:
        return self.home / "warehouse" / "banklens.duckdb"

    @property
    def models(self) -> Path:
        return self.home / "models"

    @property
    def reports(self) -> Path:
        return self.home / "reports"

    @property
    def site_data(self) -> Path:
        return self.home / "site" / "data"

    @property
    def dbt_dir(self) -> Path:
        return self.home / "transform"


def get_settings() -> Settings:
    home = Path(os.environ.get("BANKLENS_HOME", Path(__file__).resolve().parents[1]))
    return Settings(
        home=home,
        customers=int(os.environ.get("BANKLENS_CUSTOMERS", "5000")),
        seed=int(os.environ.get("BANKLENS_SEED", "42")),
    )
