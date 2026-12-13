"""Le même DAG que banklens/pipeline.py, exprimé pour Apache Airflow (cible de production).

Non exécuté dans ce dépôt (Airflow n'est pas une dépendance) : il montre le passage de l'orchestrateur local
à un ordonnanceur d'entreprise sans réécrire la logique, chaque tâche appelant le même code Python ou dbt.
"""
from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.bash import BashOperator
from airflow.operators.python import PythonOperator

from banklens.config import get_settings

S = get_settings()
DEFAULTS = {"owner": "data-platform", "retries": 1, "retry_delay": timedelta(minutes=5)}


def _call(module: str, fn: str):
    def run(**_):
        mod = __import__(module, fromlist=[fn])
        return getattr(mod, fn)(S)
    return run


with DAG(
    dag_id="banklens_daily",
    description="Sources bancaires → bronze → dbt (silver/gold/ml) → modèles → tableau de bord",
    schedule="0 5 * * *",           # chaque matin, après les arrêtés de nuit des systèmes sources
    start_date=datetime(2026, 1, 1),
    catchup=False,
    default_args=DEFAULTS,
    max_active_runs=1,
    tags=["banque", "medallion", "ml"],
) as dag:
    extract_ecb = PythonOperator(task_id="extract_ecb", python_callable=_call("banklens.ingest.ecb", "fetch"), retries=3)
    land = PythonOperator(task_id="land_files", python_callable=_call("banklens.ingest.loader", "land"))
    ingest = PythonOperator(task_id="ingest_bronze", python_callable=_call("banklens.ingest.loader", "ingest"))
    dbt_build = BashOperator(task_id="dbt_build", bash_command=f"cd {S.dbt_dir} && dbt build --profiles-dir . --fail-fast")
    ml = [PythonOperator(task_id=f"train_{n}", python_callable=_call(f"banklens.ml.{m}", "train"))
          for n, m in (("fraud", "fraud"), ("credit", "credit"), ("churn", "churn"), ("segments", "segmentation"))]
    monitor = PythonOperator(task_id="monitor_models", python_callable=_call("banklens.ml.monitoring", "run"))
    export = PythonOperator(task_id="export_dashboard", python_callable=_call("banklens.export", "run"))

    extract_ecb >> land >> ingest >> dbt_build >> ml
    ml[0] >> monitor
    ml >> export
    monitor >> export
