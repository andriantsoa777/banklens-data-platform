"""Orchestrateur BankLens : un DAG de tâches avec dépendances, reprises, chronométrage et journal d'exécution.

    python -m banklens run                      # tout, de la source au tableau de bord
    python -m banklens run --as-of 2026-06-30   # simule l'arrivée des fichiers jusqu'à une date (incrémental)
    python -m banklens run --only dbt_build train_fraud
    python -m banklens run --resimulate         # régénère les systèmes sources

Le même DAG est décrit pour Airflow dans orchestration/airflow_dag.py (cible de production).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import traceback
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

import duckdb

from banklens.config import Settings, get_settings
from banklens.log import get_logger

log = get_logger("pipeline")


@dataclass
class Task:
    name: str
    layer: str
    fn: Callable[[Settings, argparse.Namespace], dict | None]
    deps: list[str] = field(default_factory=list)
    retries: int = 0
    description: str = ""


def t_extract_ecb(s, a):
    from banklens.ingest import ecb
    return ecb.fetch(s)


def t_simulate(s, a):
    if s.sources.exists() and any(s.sources.iterdir()) and not a.resimulate:
        return {"skipped": "sources déjà présentes (--resimulate pour régénérer)"}
    import shutil

    from banklens.sources.simulator import simulate
    # nouvelles sources = nouvel environnement : zone d'atterrissage, quarantaine et entrepôt repartent de zéro
    for p in (s.landing, s.quarantine, s.warehouse.parent):
        shutil.rmtree(p, ignore_errors=True)
    return simulate(s)


def t_land(s, a):
    from banklens.ingest import loader
    return {"new_files": loader.land(s, a.as_of)}


def t_ingest(s, a):
    from banklens.ingest import loader
    return loader.ingest(s)


def t_dbt(s, a):
    env = {**os.environ, "BANKLENS_WAREHOUSE": str(s.warehouse), "DBT_SEND_ANONYMOUS_USAGE_STATS": "false"}
    dbt = os.path.join(os.path.dirname(sys.executable), "dbt")
    cmd = [dbt, "build", "--profiles-dir", ".", "--fail-fast"]
    if a.as_of:
        cmd += ["--vars", json.dumps({"observation_end": str(a.as_of)})]
    r = subprocess.run(cmd, cwd=s.dbt_dir, env=env, capture_output=True, text=True)
    res_path = s.dbt_dir / "target" / "run_results.json"
    summary = {}
    if res_path.exists():
        res = json.loads(res_path.read_text())
        kinds = {}
        for x in res["results"]:
            kind = x["unique_id"].split(".")[0]
            kinds.setdefault(kind, {}).setdefault(x["status"], 0)
            kinds[kind][x["status"]] += 1
        summary = {"by_type": kinds, "elapsed_s": round(res.get("elapsed_time", 0), 1)}
        (s.reports / "dbt_run_results.json").write_text(json.dumps(
            [{"id": x["unique_id"], "status": x["status"], "time_s": round(x["execution_time"], 2),
              "rows": (x.get("adapter_response") or {}).get("rows_affected")} for x in res["results"]], indent=1))
    if r.returncode != 0:
        tail = "\n".join((r.stdout or "").splitlines()[-25:])
        raise RuntimeError(f"dbt build a échoué :\n{tail}")
    log.info("dbt : %s", summary.get("by_type"))
    return summary


def t_fraud(s, a):
    from banklens.ml import fraud
    return fraud.train(s)


def t_credit(s, a):
    from banklens.ml import credit
    return credit.train(s)


def t_churn(s, a):
    from banklens.ml import churn
    return churn.train(s)


def t_segments(s, a):
    from banklens.ml import segmentation
    return segmentation.train(s)


def t_monitor(s, a):
    from banklens.ml import monitoring
    return monitoring.run(s)


def t_export(s, a):
    from banklens import export
    return export.run(s)


TASKS = [
    Task("extract_ecb", "Ingestion", t_extract_ecb, [], 2, "Euribor 3M depuis l'API BCE (cache si panne)"),
    Task("simulate_sources", "Sources", t_simulate, ["extract_ecb"], 0, "Systèmes sources de la banque (simulés)"),
    Task("land_files", "Ingestion", t_land, ["simulate_sources"], 1, "Dépôt des fichiers en zone d'atterrissage"),
    Task("ingest_bronze", "Bronze", t_ingest, ["land_files"], 1, "Contrats, manifeste, chargement incrémental"),
    Task("dbt_build", "Silver / Gold", t_dbt, ["ingest_bronze"], 0, "Modèles dbt + tests de qualité"),
    Task("train_fraud", "ML", t_fraud, ["dbt_build"], 0, "Détection de fraude"),
    Task("train_credit", "ML", t_credit, ["dbt_build"], 0, "Grille de score crédit"),
    Task("train_churn", "ML", t_churn, ["dbt_build"], 0, "Attrition à 90 jours"),
    Task("train_segments", "ML", t_segments, ["dbt_build"], 0, "Segmentation clients"),
    Task("monitor_models", "MLOps", t_monitor, ["train_fraud"], 0, "Dérive des données (PSI)"),
    Task("export_dashboard", "Restitution", t_export,
         ["train_fraud", "train_credit", "train_churn", "train_segments", "monitor_models"], 0, "Données du tableau de bord"),
]


def topo(tasks: list[Task]) -> list[Task]:
    by, done, out = {t.name: t for t in tasks}, set(), []

    def visit(t: Task, stack=()):
        if t.name in done:
            return
        if t.name in stack:
            raise ValueError(f"cycle dans le DAG : {stack}")
        for d in t.deps:
            visit(by[d], stack + (t.name,))
        done.add(t.name)
        out.append(t)

    for t in tasks:
        visit(t)
    return out


def run(args: argparse.Namespace) -> int:
    s = get_settings()
    s.reports.mkdir(parents=True, exist_ok=True)
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:4]
    order = topo(TASKS)
    wanted = set(args.only) if args.only else {t.name for t in order}
    status: dict[str, str] = {}
    records = []
    t_run = time.perf_counter()
    log.info("exécution %s · %d tâches · %d clients", run_id, len(wanted), s.customers)
    for t in order:
        if t.name not in wanted:
            continue
        if any(status.get(d) == "failed" or status.get(d) == "upstream_failed" for d in t.deps):
            status[t.name] = "upstream_failed"
            records.append({"task": t.name, "layer": t.layer, "status": "upstream_failed", "attempts": 0, "seconds": 0})
            continue
        for attempt in range(1, t.retries + 2):
            t0 = time.perf_counter()
            log.info("▶ %s", t.name)
            try:
                out = t.fn(s, args) or {}
                dt = time.perf_counter() - t0
                status[t.name] = "success"
                records.append({"task": t.name, "layer": t.layer, "description": t.description, "deps": t.deps,
                                "status": "success", "attempts": attempt, "seconds": round(dt, 1), "output": out})
                log.info("✔ %s (%.1f s)", t.name, dt)
                break
            except Exception as exc:  # noqa: BLE001
                dt = time.perf_counter() - t0
                log.error("✖ %s, tentative %d : %s", t.name, attempt, exc)
                if attempt > t.retries:
                    status[t.name] = "failed"
                    records.append({"task": t.name, "layer": t.layer, "deps": t.deps, "status": "failed",
                                    "attempts": attempt, "seconds": round(dt, 1), "error": str(exc)[:2000],
                                    "trace": traceback.format_exc()[-1500:]})
                else:
                    time.sleep(2 * attempt)
    total = round(time.perf_counter() - t_run, 1)
    ok = all(v == "success" for v in status.values())
    run_doc = {"run_id": run_id, "started_at": datetime.now(UTC).isoformat(timespec="seconds"),
               "status": "success" if ok else "failed", "seconds": total, "customers": s.customers,
               "as_of": str(args.as_of) if args.as_of else None, "tasks": records}
    (s.reports / "last_run.json").write_text(json.dumps(run_doc, indent=2, ensure_ascii=False, default=str))
    try:
        with duckdb.connect(str(s.warehouse)) as con:
            con.execute("CREATE SCHEMA IF NOT EXISTS ops")
            con.execute("CREATE TABLE IF NOT EXISTS ops.pipeline_runs (run_id VARCHAR, finished_at TIMESTAMP, status VARCHAR, "
                        "seconds DOUBLE, customers INTEGER, as_of VARCHAR)")
            con.execute("CREATE TABLE IF NOT EXISTS ops.task_runs (run_id VARCHAR, task VARCHAR, layer VARCHAR, status VARCHAR, "
                        "attempts INTEGER, seconds DOUBLE, detail VARCHAR)")
            con.execute("INSERT INTO ops.pipeline_runs VALUES (?, now(), ?, ?, ?, ?)",
                        [run_id, run_doc["status"], total, s.customers, run_doc["as_of"]])
            con.executemany("INSERT INTO ops.task_runs VALUES (?,?,?,?,?,?,?)",
                            [[run_id, r["task"], r["layer"], r["status"], r["attempts"], r["seconds"],
                              json.dumps(r.get("output") or r.get("error"), ensure_ascii=False, default=str)[:4000]]
                             for r in records])
    except Exception as exc:  # noqa: BLE001
        log.warning("journal d'exécution non écrit en base : %s", exc)
    if status.get("export_dashboard") == "success":
        from banklens import export
        export.run(s)  # le tableau de bord affiche le journal de CETTE exécution
    log.info("%s en %.1f s", "SUCCÈS" if ok else "ÉCHEC", total)
    return 0 if ok else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="banklens")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="exécuter le pipeline")
    r.add_argument("--as-of", type=date.fromisoformat, default=None)
    r.add_argument("--only", nargs="*")
    r.add_argument("--resimulate", action="store_true")
    sub.add_parser("dag", help="afficher le DAG")
    a = p.parse_args(argv)
    if a.cmd == "dag":
        for t in topo(TASKS):
            print(f"{t.layer:<14} {t.name:<18} ← {', '.join(t.deps) or '—'}")
        return 0
    return run(a)


if __name__ == "__main__":
    sys.exit(main())
