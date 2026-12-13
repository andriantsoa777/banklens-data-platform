import numpy as np

from banklens.ml.common import psi, psi_status
from banklens.pipeline import TASKS, topo
from banklens.sources.simulator import file_day


def test_psi_zero_for_identical_distributions():
    x = np.random.default_rng(0).normal(size=5000)
    assert psi(x, x) < 1e-6


def test_psi_detects_shift():
    rng = np.random.default_rng(0)
    assert psi(rng.normal(size=5000), rng.normal(1.0, 1, 5000)) > 0.25
    assert psi_status(0.05) == "stable" and psi_status(0.3) == "dérive"


def test_dag_is_acyclic_and_ordered():
    order = [t.name for t in topo(TASKS)]
    for t in TASKS:
        for d in t.deps:
            assert order.index(d) < order.index(t.name)


def test_file_day_parsing():
    from pathlib import Path
    assert str(file_day(Path("card_processor/2026/03/14/authorizations.jsonl.gz"))) == "2026-03-14"
    assert str(file_day(Path("core_banking/movements/movements_20250102.csv"))) == "2025-01-02"
    assert str(file_day(Path("card_disputes/disputes_202602.csv"))) == "2026-02-28"
