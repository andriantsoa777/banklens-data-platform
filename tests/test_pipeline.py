"""Tests de bout en bout sur une petite banque simulée."""
import json

import duckdb
import pytest


def q(s, sql):
    with duckdb.connect(str(s.warehouse), read_only=True) as con:
        return con.execute(sql).fetchall()


def test_ingestion_is_idempotent(built):
    from banklens.ingest import loader
    before = q(built, "SELECT count(*) FROM bronze.card_authorizations_raw")[0][0]
    out = loader.ingest(built)
    assert all(v["files"] == 0 for v in out["sources"].values())
    assert q(built, "SELECT count(*) FROM bronze.card_authorizations_raw")[0][0] == before


def test_contract_violation_goes_to_quarantine(built, tmp_path):
    from banklens.ingest import loader
    bad = built.landing / "core_banking" / "movements" / "movements_20991231.csv"
    bad.write_text("movement_id;account_id\nX;Y\n")
    try:
        out = loader.ingest(built)
        assert out["sources"]["movements"]["rejected"] == 1
        assert (built.quarantine / "core_banking" / "movements" / bad.name).exists()
        st = q(built, f"SELECT status FROM ops.ingestion_manifest WHERE file_path LIKE '%{bad.name}'")[0][0]
        assert st == "REJECTED"
    finally:
        bad.unlink()


def test_no_pii_in_silver_or_gold(built):
    cols = {r[0] for r in q(built, "SELECT column_name FROM information_schema.columns WHERE table_schema IN ('silver','gold','ml')")}
    assert not cols & {"first_name", "last_name", "email", "phone"}


def test_replay_duplicates_removed(built):
    dup = q(built, "SELECT count(*) - count(DISTINCT event_id) FROM gold.fct_card_transactions")[0][0]
    raw_dup = q(built, "SELECT count(*) - count(DISTINCT event_id) FROM bronze.card_authorizations_raw")[0][0]
    assert raw_dup > 0 and dup == 0


def test_scd2_keeps_one_current_version(built):
    assert q(built, "SELECT count(*) FROM gold.dim_customer_history WHERE is_current")[0][0] == \
        q(built, "SELECT count(DISTINCT customer_id) FROM gold.dim_customer_history")[0][0]


def test_reconciliation_card_to_ledger(built):
    a, b = q(built, """SELECT (SELECT sum(amount) FROM gold.fct_card_transactions WHERE status='APPROVED'),
                              (SELECT -sum(signed_amount) FROM gold.fct_ledger WHERE source='CARTE')""")[0]
    assert abs(float(a) - float(b)) < 0.01


def test_models_registered_with_metrics(built):
    reg = json.loads((built.models / "registry.json").read_text())["models"]
    assert {"fraud", "credit", "churn", "segments"} <= set(reg)
    assert reg["fraud"]["champion"]["metrics"]["roc_auc"] > 0.8


def test_dashboard_export_is_complete(built):
    d = json.loads((built.site_data / "dashboard.json").read_text())
    for k in ("kpis", "monthly", "ml", "platform", "customers"):
        assert d[k]
    assert d["platform"]["tests"]["fail"] == 0


@pytest.fixture
def client(built):
    from fastapi.testclient import TestClient

    from api import main
    main.registry.cache_clear()
    main.model.cache_clear()
    return TestClient(main.app)


def test_api_scores_fraud_and_credit(client, built):
    assert client.get("/health").json()["status"] == "ok"
    risky = client.post("/score/fraud", json={"amount": 900, "hour": 3, "is_foreign": 1, "merchant_high_risk": 1,
                                              "channel": "ECOM", "category": "Électronique", "n_tx_1h": 3,
                                              "is_new_merchant": 1, "is_new_country": 1, "avg_amount_90d": 40}).json()
    safe = client.post("/score/fraud", json={"amount": 25, "hour": 12, "category": "Supermarché"}).json()
    assert risky["fraud_probability"] > safe["fraud_probability"]
    cr = client.post("/score/credit", json={"debt_to_income": 0.2, "age_at_origination": 40}).json()
    assert cr["grade"] in "ABCDE" and 0 <= cr["pd_9m"] <= 1
    cid = q(built, "SELECT customer_id FROM gold.mart_customer_360 LIMIT 1")[0][0]
    assert client.get(f"/customers/{cid}").json()["customer_id"] == cid
    assert client.get("/customers/INCONNU").status_code == 404
