"""Ingestion : systèmes sources → zone d'atterrissage → couche bronze (DuckDB).

Principes
  * Idempotent : chaque fichier est identifié par son chemin + SHA-256 dans ops.ingestion_manifest ;
    relancer l'ingestion ne recharge jamais deux fois le même fichier.
  * Incrémental : seuls les nouveaux fichiers sont lus (« --as-of » simule l'arrivée jour après jour).
  * Brut et traçable : en bronze tout reste en texte (sauf Parquet, déjà typé) ; chaque ligne porte
    _source_file, _batch_id, _ingested_at. Aucune règle métier ici : elles vivent dans dbt.
  * Contrats : un fichier non conforme part en quarantaine avec la raison du rejet.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import uuid
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import pandas as pd
import yaml

from banklens.config import Settings
from banklens.ingest.ecb import FILE as ECB_FILE
from banklens.log import get_logger
from banklens.sources.simulator import file_day

log = get_logger("ingest")
CONTRACTS = yaml.safe_load((Path(__file__).parent / "contracts.yml").read_text())["sources"]

OPS_DDL = """
CREATE SCHEMA IF NOT EXISTS bronze;
CREATE SCHEMA IF NOT EXISTS ops;
CREATE TABLE IF NOT EXISTS ops.ingestion_manifest (
    file_path VARCHAR PRIMARY KEY, source VARCHAR, sha256 VARCHAR, bytes BIGINT, rows BIGINT,
    status VARCHAR, error VARCHAR, batch_id VARCHAR, ingested_at TIMESTAMP);
"""


def connect(settings: Settings) -> duckdb.DuckDBPyConnection:
    settings.warehouse.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(settings.warehouse))
    con.execute(OPS_DDL)
    return con


def land(settings: Settings, as_of: date | None = None) -> int:
    """Copie dans la zone d'atterrissage les fichiers sources disponibles à la date as_of (dépôt SFTP simulé)."""
    n = 0
    for src in sorted(settings.sources.rglob("*")):
        if not src.is_file():
            continue
        d = file_day(src.relative_to(settings.sources))
        if as_of and d and d > as_of:
            continue
        dst = settings.landing / src.relative_to(settings.sources)
        if not dst.exists() or dst.stat().st_size != src.stat().st_size or dst.stat().st_mtime < src.stat().st_mtime:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            n += 1
    log.info("zone d'atterrissage : %d nouveaux fichiers%s", n, f" (jusqu'au {as_of})" if as_of else "")
    return n


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _columns(con, fmt: str, path: Path) -> list[str]:
    p = str(path)
    if fmt in ("csv", "csv_comma"):
        sep = ";" if fmt == "csv" else ","
        return [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_csv('{p}', delim='{sep}', header=true, all_varchar=true)").fetchall()]
    if fmt == "jsonl":
        return [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_json('{p}', format='newline_delimited')").fetchall()]
    if fmt == "parquet":
        return [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet('{p}')").fetchall()]
    if fmt == "api_pages":
        first = json.loads(path.read_text())["data"]
        return list(first[0].keys()) if first else []
    raise ValueError(fmt)


def _read_api(path: Path) -> pd.DataFrame:
    """Suit le curseur d'une collection paginée (page_001 → next_cursor → ...)."""
    rows, page = [], path
    while True:
        body = json.loads(page.read_text())
        rows.extend(body["data"])
        if not body.get("next_cursor"):
            break
        page = page.parent / f"{body['next_cursor']}.json"
    df = pd.DataFrame(rows)
    return df.astype(str).where(df.notna(), None)


def _select(fmt: str, files: list[Path]) -> str:
    lst = "[" + ",".join(f"'{f}'" for f in files) + "]"
    if fmt == "csv":
        return f"SELECT * FROM read_csv({lst}, delim=';', header=true, all_varchar=true, union_by_name=true, filename=true)"
    if fmt == "csv_comma":
        return f"SELECT * FROM read_csv({lst}, delim=',', header=true, all_varchar=true, union_by_name=true, filename=true)"
    if fmt == "jsonl":
        return (f"SELECT * FROM read_json({lst}, format='newline_delimited', union_by_name=true, filename=true, "
                "columns={event_id:'VARCHAR', event_ts:'VARCHAR', card_id:'VARCHAR', account_id:'VARCHAR', "
                "merchant_id:'VARCHAR', amount:'VARCHAR', currency:'VARCHAR', channel:'VARCHAR', entry_mode:'VARCHAR', "
                "terminal_country:'VARCHAR', status:'VARCHAR'})")
    if fmt == "parquet":
        return f"SELECT * FROM read_parquet({lst}, union_by_name=true, filename=true)"
    raise ValueError(fmt)


def _append(con, table: str, select_sql: str, batch: str, prefix: str) -> None:
    now = datetime.now(UTC).replace(tzinfo=None)
    full = (f"SELECT * EXCLUDE (filename), replace(filename, '{prefix}', '') AS _source_file, '{batch}' AS _batch_id, "
            f"TIMESTAMP '{now:%Y-%m-%d %H:%M:%S}' AS _ingested_at FROM ({select_sql})")
    exists = con.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema||'.'||table_name = ?",
                         [table]).fetchone()[0]
    if exists:
        con.execute(f"INSERT INTO {table} BY NAME {full}")
    else:
        con.execute(f"CREATE TABLE {table} AS {full}")


def ingest(settings: Settings, con: duckdb.DuckDBPyConnection | None = None) -> dict:
    own = con is None
    con = con or connect(settings)
    batch = datetime.now(UTC).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:6]
    known = {r[0]: r[1] for r in con.execute("SELECT file_path, sha256 FROM ops.ingestion_manifest").fetchall()}
    summary = {}
    prefix = str(settings.landing) + "/"
    for name, c in CONTRACTS.items():
        files = sorted(settings.landing.glob(c["pattern"]))
        new, rejected, manifest = [], 0, []
        for f in files:
            rel = f.relative_to(settings.landing).as_posix()
            sha = _sha(f)
            if known.get(rel) == sha:
                continue  # déjà chargé à l'identique : idempotence
            if rel in known:
                log.warning("%s : contenu modifié depuis le dernier chargement → nouvelle version ingérée", rel)
            try:
                cols = _columns(con, c["format"], f)
                missing = [x for x in c["required"] if x not in cols]
                if missing:
                    raise ValueError(f"colonnes manquantes : {missing}")
            except Exception as exc:  # noqa: BLE001 - tout fichier illisible part en quarantaine
                q = settings.quarantine / rel
                q.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, q)
                manifest.append((rel, name, sha, f.stat().st_size, 0, "REJECTED", str(exc)[:300]))
                rejected += 1
                continue
            new.append((f, rel, sha))
        rows_by_file: dict[str, int] = {}
        if new:
            if c["format"] == "api_pages":
                frames = []
                for f, rel, _ in new:
                    df = _read_api(f)
                    df["filename"] = str(f)
                    frames.append(df)
                    rows_by_file[rel] = len(df)
                con.register("api_df", pd.concat(frames, ignore_index=True))
                _append(con, c["table"], "SELECT * FROM api_df", batch, prefix)
                con.unregister("api_df")
            else:
                for i in range(0, len(new), 400):
                    chunk = [f for f, _, _ in new[i:i + 400]]
                    _append(con, c["table"], _select(c["format"], chunk), batch, prefix)
                rows_by_file = dict(con.execute(
                    f"SELECT _source_file, count(*) FROM {c['table']} WHERE _batch_id = ? GROUP BY 1", [batch]).fetchall())
            for f, rel, sha in new:
                manifest.append((rel, name, sha, f.stat().st_size, rows_by_file.get(rel, 0), "LOADED", None))
        if manifest:
            now = datetime.now(UTC).replace(tzinfo=None)
            con.executemany("INSERT OR REPLACE INTO ops.ingestion_manifest VALUES (?,?,?,?,?,?,?,?,?)",
                            [m + (batch, now) for m in manifest])
        loaded = sum(rows_by_file.values())
        summary[name] = {"files": len(new), "rows": loaded, "rejected": rejected}
        if new or rejected:
            log.info("%-20s %5d fichiers  %10d lignes  %d rejetés", name, len(new), loaded, rejected)

    # référentiel externe (BCE) : rechargé en entier à chaque exécution (petit, fait foi)
    ecb = settings.reference / ECB_FILE
    con.execute(f"CREATE OR REPLACE TABLE bronze.ecb_euribor_raw AS SELECT *, '{ECB_FILE}' AS _source_file, "
                f"'{batch}' AS _batch_id, now()::TIMESTAMP AS _ingested_at FROM read_csv('{ecb}', all_varchar=true)")
    if own:
        con.close()
    return {"batch_id": batch, "sources": summary}
