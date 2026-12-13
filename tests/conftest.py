"""Les tests construisent une petite banque (300 clients) dans un dossier temporaire et y jouent tout le pipeline
une fois par session : ils vérifient le comportement de bout en bout, pas seulement des fonctions isolées."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def bank(tmp_path_factory):
    home = tmp_path_factory.mktemp("banklens")
    (home / "data").mkdir()
    shutil.copytree(ROOT / "data" / "reference", home / "data" / "reference")
    os.symlink(ROOT / "transform", home / "transform")
    os.environ.update({"BANKLENS_HOME": str(home), "BANKLENS_CUSTOMERS": "300", "BANKLENS_SEED": "7"})
    from banklens.config import get_settings
    return get_settings()


@pytest.fixture(scope="session")
def built(bank):
    """Pipeline complet hors réseau (le cache BCE versionné suffit)."""
    from banklens.ingest import loader
    from banklens.pipeline import main
    from banklens.sources.simulator import simulate

    simulate(bank)
    loader.land(bank)
    loader.ingest(bank)
    assert main(["run", "--only", "dbt_build", "train_fraud", "train_credit", "train_churn", "train_segments",
                 "monitor_models", "export_dashboard"]) == 0
    return bank
