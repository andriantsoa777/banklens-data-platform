"""Restitution : rassemble les marts gold, les rapports ML et le journal d'exécution en un fichier JSON
consommé par le tableau de bord statique (site/), publiable tel quel sur GitHub Pages."""
from __future__ import annotations

import json
import math
from datetime import UTC, date, datetime
from decimal import Decimal

import duckdb
import pandas as pd

from banklens.config import Settings
from banklens.log import get_logger

log = get_logger("export")


def _clean(o):
    if isinstance(o, Decimal):
        o = float(o)
    if isinstance(o, float):
        return None if (math.isnan(o) or math.isinf(o)) else round(o, 4)
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, (pd.Timestamp, datetime, date)):
        return str(o)[:10]
    if hasattr(o, "item"):
        return _clean(o.item())
    return o


def _rows(con, sql: str) -> list[dict]:
    df = con.execute(sql).df()
    for c in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[c]):
            df[c] = df[c].dt.strftime("%Y-%m-%d")
    return df.to_dict("records")


def _report(settings: Settings, name: str) -> dict:
    p = settings.reports / "ml" / f"{name}.json"
    return json.loads(p.read_text()) if p.exists() else {}


def run(settings: Settings) -> dict:
    con = duckdb.connect(str(settings.warehouse), read_only=True)
    q = lambda sql: _rows(con, sql)  # noqa: E731
    one = lambda sql: con.execute(sql).fetchone()  # noqa: E731

    monthly = q("SELECT * FROM gold.mart_kpi_monthly ORDER BY month_start")
    last, prev12 = monthly[-1], monthly[-13] if len(monthly) >= 13 else monthly[0]
    nbi_12 = sum(m["net_banking_income"] for m in monthly[-12:])
    nbi_prev = sum(m["net_banking_income"] for m in monthly[-24:-12]) if len(monthly) >= 24 else None
    churn_12 = sum(m["churned_customers"] for m in monthly[-12:]) / (sum(m["customers_in_book"] for m in monthly[-12:]) / 12)
    card_12 = sum(m["card_volume"] for m in monthly[-12:])
    fraud_12 = sum(m["fraud_losses"] for m in monthly[-12:])
    n_cust, n_active = one("SELECT count(*), count(*) FILTER (WHERE NOT is_churned) FROM gold.dim_customer")
    loans = one("SELECT count(*), sum(principal), sum(outstanding_principal), avg(is_default::int) FROM gold.fct_loans")
    obs_def = one("SELECT avg(default_in_horizon::int) FROM ml.ml_credit_features WHERE is_observable AND has_history")[0]

    kpis = {
        "customers_active": n_active, "customers_total": n_cust,
        "active_users_month": last["active_customers"], "active_users_delta": last["active_customers"] - prev12["active_customers"],
        "deposits": last["deposits"], "deposits_prev12": prev12["deposits"],
        "nbi_12m": nbi_12, "nbi_prev": nbi_prev, "card_volume_12m": card_12,
        "fraud_loss_bps": 10_000 * fraud_12 / card_12 if card_12 else None, "fraud_losses_12m": fraud_12,
        "churn_rate_12m_pct": 100 * churn_12, "loans": loans[0], "loan_production": loans[1], "loan_outstanding": loans[2],
        "default_rate_9m_pct": 100 * (obs_def or 0), "as_of": last["month_start"],
    }

    tables = q("""SELECT schema_name AS schema, table_name AS name, estimated_size AS rows
                  FROM duckdb_tables() WHERE schema_name IN ('bronze','silver','gold','ml','ops','reference')
                  ORDER BY 1, 2""")
    manifest = q("""SELECT source, count(*) AS files, sum(rows) AS rows, round(sum(bytes) / 1e6, 1) AS mb,
                           count(*) FILTER (WHERE status = 'REJECTED') AS rejected, max(ingested_at)::VARCHAR AS last_ingested
                    FROM ops.ingestion_manifest GROUP BY 1 ORDER BY rows DESC""")
    runs = q("SELECT run_id, finished_at::VARCHAR AS finished_at, status, seconds, as_of FROM ops.pipeline_runs ORDER BY finished_at DESC LIMIT 8") \
        if one("SELECT count(*) FROM duckdb_tables() WHERE schema_name='ops' AND table_name='pipeline_runs'")[0] else []
    last_run = json.loads((settings.reports / "last_run.json").read_text()) if (settings.reports / "last_run.json").exists() else {}
    dbt_res = json.loads((settings.reports / "dbt_run_results.json").read_text()) if (settings.reports / "dbt_run_results.json").exists() else []
    tests = [r for r in dbt_res if r["id"].startswith("test.")]
    registry = json.loads((settings.models / "registry.json").read_text()) if (settings.models / "registry.json").exists() else {}

    sample = q("""
        WITH s AS (
            SELECT c.*, ch.churn_probability, ch.churn_risk, sg.persona, cr.score AS credit_score, cr.grade AS credit_grade
            FROM gold.mart_customer_360 c
            LEFT JOIN ml.churn_scores ch USING (customer_id)
            LEFT JOIN ml.customer_segments sg USING (customer_id)
            LEFT JOIN (SELECT customer_id, arg_max(score, loan_id) AS score, arg_max(grade, loan_id) AS grade
                       FROM ml.credit_scores GROUP BY 1) cr USING (customer_id)
            WHERE NOT c.is_churned
        )
        SELECT * FROM (SELECT * FROM s ORDER BY churn_probability DESC NULLS LAST LIMIT 40)
        UNION ALL BY NAME
        SELECT * FROM (SELECT * FROM s WHERE customer_id NOT IN (SELECT customer_id FROM s ORDER BY churn_probability DESC NULLS LAST LIMIT 40)
                       USING SAMPLE 160 ROWS (reservoir, 7))
    """)
    for r in sample:
        r["products"] = list(r["products"]) if r.get("products") is not None else []

    data = {
        "meta": {"generated_at": datetime.now(UTC).isoformat(timespec="seconds"), "period_start": monthly[0]["month_start"],
                 "period_end": last["month_start"], "simulated": True, "customers_simulated": settings.customers},
        "kpis": kpis,
        "monthly": monthly,
        "by_segment": q("""SELECT segment, count(*) AS customers, round(100*avg(is_churned::int),2) AS churn_rate_pct,
                                  round(avg(monthly_income),0) AS avg_income FROM gold.dim_customer GROUP BY 1 ORDER BY 2 DESC"""),
        "by_age": q("""SELECT age_band, count(*) AS customers, round(100*avg(is_churned::int),2) AS churn_rate_pct,
                              round(avg(avg_monthly_spend_3m) FILTER (WHERE NOT is_churned),0) AS avg_spend
                       FROM gold.mart_customer_360 GROUP BY 1 ORDER BY 1"""),
        "regions": q("SELECT * FROM gold.mart_region"),
        "cohorts": q("""SELECT 'T' || quarter(cohort_month) || ' ' || year(cohort_month) AS cohort, min(cohort_month) AS start,
                             months_since_signup AS m, sum(cohort_size) AS cohort_size,
                             round(100.0 * sum(active_customers) / sum(cohort_size), 1) AS retention_pct
                      FROM gold.mart_cohort_retention WHERE months_since_signup BETWEEN 1 AND 18
                      GROUP BY 1, 3 ORDER BY 2, 3"""),
        "rfm": q("""SELECT rfm_segment, count(*) AS customers, round(avg(monetary_90d),0) AS avg_monetary,
                           round(avg(frequency_90d),1) AS avg_frequency, round(avg(recency_days),1) AS avg_recency
                    FROM gold.mart_rfm GROUP BY 1 ORDER BY 2 DESC"""),
        "categories": q("""SELECT category, count(*) AS transactions, round(sum(amount),0) AS volume, round(avg(amount),2) AS avg_amount
                           FROM gold.fct_card_transactions WHERE status='APPROVED' AND event_date > DATE '2025-11-30'
                           GROUP BY 1 ORDER BY volume DESC"""),
        "fraud_weekly": q("""SELECT date_trunc('week', event_date)::DATE AS week, sum(transactions) AS transactions,
                                    sum(fraud_cases) AS fraud_cases, round(sum(fraud_amount),0) AS fraud_amount
                             FROM gold.mart_fraud_daily GROUP BY 1 ORDER BY 1"""),
        "fraud_profile": q("SELECT * FROM gold.mart_fraud_profile ORDER BY dimension, value"),
        "label_delay": q("""SELECT least(label_delay_days, 40) AS days, count(*) AS n FROM gold.fct_card_fraud_labels GROUP BY 1 ORDER BY 1"""),
        "vintages": q("SELECT vintage, months_on_book, loans_observed, cumulative_default_pct FROM gold.mart_loan_vintage WHERE vintage_start >= DATE '2024-07-01' ORDER BY vintage_start, months_on_book"),
        "rates": q("""SELECT strftime(e.month, '%Y-%m') AS month, round(e.euribor_3m_pct, 3) AS euribor_3m_pct,
                             round(avg(l.annual_rate_pct) FILTER (WHERE l.product='IMMOBILIER'), 3) AS rate_mortgage,
                             round(avg(l.annual_rate_pct) FILTER (WHERE l.product='CONSOMMATION'), 3) AS rate_consumer,
                             round(avg(l.annual_rate_pct) FILTER (WHERE l.product='AUTO'), 3) AS rate_auto
                      FROM silver.stg_euribor e
                      LEFT JOIN gold.fct_loans l ON date_trunc('month', l.origination_date) = e.month
                      WHERE e.month >= DATE '2024-01-01' GROUP BY e.month, e.euribor_3m_pct ORDER BY e.month"""),
        "loan_products": q("""SELECT product, count(*) AS loans, round(sum(principal),0) AS principal, round(avg(annual_rate_pct),2) AS avg_rate,
                                     round(100*avg(is_default::int),2) AS default_pct FROM gold.fct_loans GROUP BY 1 ORDER BY 3 DESC"""),
        "ml": {"fraud": _report(settings, "fraud"), "credit": _report(settings, "credit"), "churn": _report(settings, "churn"),
               "segments": _report(settings, "segments"), "monitoring": _report(settings, "monitoring")},
        "platform": {
            "tables": tables, "manifest": manifest, "runs": runs, "last_run": last_run,
            "dq": q("SELECT * FROM ops.ops_data_quality"),
            "tests": {"total": len(tests), "pass": sum(t["status"] == "pass" for t in tests),
                      "warn": sum(t["status"] == "warn" for t in tests), "fail": sum(t["status"] in ("fail", "error") for t in tests),
                      "list": [{"name": t["id"].split(".")[2], "status": t["status"]} for t in tests]},
            "models_built": sum(1 for r in dbt_res if r["id"].startswith("model.")),
            "registry": {k: v["champion"] | {"previous_versions": len(v.get("history", []))} for k, v in registry.get("models", {}).items()},
        },
        "customers": sample,
    }
    con.close()
    settings.site_data.mkdir(parents=True, exist_ok=True)
    out = settings.site_data / "dashboard.json"
    out.write_text(json.dumps(_clean(data), ensure_ascii=False, separators=(",", ":"), default=str))
    log.info("tableau de bord : %s (%.0f Ko)", out, out.stat().st_size / 1024)
    return {"file": str(out.relative_to(settings.home)), "kb": round(out.stat().st_size / 1024)}
