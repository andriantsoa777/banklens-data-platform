<div align="center">

# BankLens

### Plateforme de données bancaires : de la source à la décision

**Data engineering · Data analysis · Data science** sur un même socle, de l'ingestion des systèmes d'une banque de détail jusqu'aux modèles en production.

[Tableau de bord en ligne](https://andriantsoa777.github.io/banklens-data-platform/) · [Dossier d'architecture (PDF)](docs/architecture/BankLens_Architecture.pdf) · [Lancer en local](#lancer-le-projet)

![CI](https://github.com/andriantsoa777/banklens-data-platform/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/python-3.12%20%7C%203.13-338ced)
![dbt](https://img.shields.io/badge/dbt-core%201.12-e76624)
![DuckDB](https://img.shields.io/badge/DuckDB-2.0-d28e05)
![scikit-learn](https://img.shields.io/badge/scikit--learn-1.10-00a888)

<img src="docs/screenshots/hero.png" alt="Page d'accueil de BankLens : le parcours de la donnée" width="100%">

</div>

## En bref

| | |
|---|---|
| **Sources** | 5 systèmes bancaires simulés (core banking, monétique, crédit, CRM, référentiel) + **Euribor 3 mois réel** (API de la BCE) |
| **Volume** | 5 000 clients · 1 548 fichiers · 2 415 257 lignes brutes · 23 mois |
| **Entrepôt** | DuckDB, architecture médaillon bronze → silver → gold → ml |
| **Transformation** | dbt : 39 modèles, 44 tests, SCD2, modèle incrémental |
| **Fraude carte** | 91 % des fraudes détectées avec 6,2 alertes/jour (règle métier : 37 %, 17 alertes/jour) |
| **Score de crédit** | grille WoE + logistique, AUC hors période 0,724 (ancienne note : 0,523) |
| **Attrition** | AUC 0,866, lift ×6,5 sur le top 10 %, profondeur de campagne optimisée (+2 888 € net) |
| **Segmentation** | K-means, 4 personas |
| **Industrialisation** | orchestrateur DAG, registre de modèles, PSI, API FastAPI, Docker, CI GitHub Actions, GitHub Pages |

> **Pourquoi des données simulées ?** Le secret bancaire et le RGPD interdisent d'utiliser de vraies données clients. Le simulateur reproduit les formats et les défauts réels (doublons de rejeu, arrivées tardives, dates au format français, revenus manquants, litiges orphelins…) pour démontrer que le pipeline les traite. L'Euribor, lui, est réel.

## Architecture

```mermaid
flowchart LR
  subgraph Sources
    CB[Core banking<br/>CSV ;]
    MO[Monétique<br/>JSONL.gz / jour]
    CR[Crédit<br/>Parquet]
    CRM[CRM<br/>API paginée]
    ECB[BCE Euribor<br/>API réelle]
  end
  Sources --> L[Atterrissage<br/>--as-of]
  L -->|contrats · SHA-256 · quarantaine| B[(Bronze)]
  B -->|dbt staging| S[(Silver)]
  S -->|étoile · SCD2 · marts| G[(Gold)]
  G --> ML[(ML features)]
  ML --> M1[Fraude] & M2[Crédit] & M3[Attrition] & M4[Segments]
  M1 & M2 & M3 & M4 --> R[Registre · PSI]
  G --> DB[Tableau de bord]
  R --> API[API FastAPI]
```

Le détail (schéma en étoile, qualité, choix et compromis, passage au cloud) est dans le **[dossier d'architecture PDF](docs/architecture/BankLens_Architecture.pdf)**.

## Data engineering

- **Ingestion** ([banklens/ingest](banklens/ingest)) : contrats de données YAML par source, manifeste SHA-256 (idempotence, fichiers modifiés détectés et rechargés), quarantaine avec la cause du rejet, lignage `_source_file` / `_batch_id` / `_ingested_at`, API CRM paginée par curseur, repli sur le cache si l'API de la BCE ne répond pas.
- **Incrémental** : `--as-of` simule l'arrivée des fichiers jour après jour ; `make incremental` charge jusqu'au 30 juin, puis seuls les nouveaux fichiers sont lus.
- **Transformation** ([transform](transform)) : staging typé et dédoublonné, historique client en **SCD2**, `fct_card_transactions` **incrémental**, grand livre unifié, soldes quotidiens reconstitués, marts (KPI, cohortes, RFM, client 360°, millésimes de crédit, régions).
- **Qualité** : 44 tests dbt (unicité, intégrité référentielle, rapprochement carte ↔ grand livre, soldes ↔ écritures, non-chevauchement SCD2…), table `ops_data_quality`.
- **RGPD** : nom, prénom et téléphone restent en bronze ; l'e-mail est pseudonymisé en SHA-256 ; un test vérifie qu'aucune donnée personnelle ne dépasse bronze.
- **Orchestration** ([banklens/pipeline.py](banklens/pipeline.py)) : DAG de 11 tâches, reprises, journal `ops.pipeline_runs` / `ops.task_runs` ; équivalent Airflow dans [orchestration/airflow_dag.py](orchestration/airflow_dag.py).

## Data analysis

PNB décomposé (frais, agios, interchange, marge d'intérêt), encours de dépôts, attrition, rétention par cohorte, segmentation RFM, profil de la fraude, courbes de millésime de crédit, taux clients comparés à l'Euribor, vue client 360°. Le tableau de bord en présente l'essentiel : quatre indicateurs de direction, un graphique au choix.

<img src="docs/screenshots/donnees.png" alt="Qualité des données" width="49%"> <img src="docs/screenshots/analyse.png" alt="Indicateurs de direction" width="49%">

## Data science

| Modèle | Méthode | Points clés |
|---|---|---|
| Fraude carte | HistGradientBoosting | variables par fenêtres SQL sans fuite du futur, découpage temporel, étiquettes mûres, **seuil choisi par le coût**, comparaison à la règle métier |
| Score de crédit | WoE / IV + régression logistique → grille de points | variables à la date d'octroi (SCD2), validation hors période + CV répétée, challenger boosting, calibration, classes A→E |
| Attrition 90 jours | HistGradientBoosting sur photos mensuelles | courbe de gains, lift, **profondeur de campagne optimale** par le gain net |
| Segmentation | K-means, k choisi par silhouette | personas nommés automatiquement |

Chaque modèle est versionné dans un registre (SHA-256, métriques, historique) et surveillé par PSI. L'API sert les scores :

```bash
curl -X POST localhost:8000/score/credit -H 'content-type: application/json' -d '{"debt_to_income": 0.31, "age_at_origination": 29, "days_negative_90d": 6, "employment": "CDD"}'
# → score en points, classe A–E, probabilité de défaut à 9 mois et détail des points par variable
```

<img src="docs/screenshots/modeles.png" alt="Les modèles comparés à l'existant" width="49%"> <img src="docs/screenshots/simulateur.png" alt="Simulateur de score de crédit" width="49%">

Le **simulateur** rejoue la vraie grille de score dans le navigateur : on modifie le dossier, le score, la classe et la probabilité de défaut se recalculent.

## Lancer le projet

```bash
make install        # environnement virtuel + dépendances
make run            # pipeline complet (≈ 3 min pour 5 000 clients)
make incremental    # démonstration : chargement jusqu'au 30/06, puis reprise incrémentale
make site           # tableau de bord sur http://localhost:8080
make api            # API de scoring (FastAPI) sur http://localhost:8000/docs
make test           # tests de bout en bout (banque de 300 clients)
make docs           # régénère le dossier d'architecture PDF
```

Ou avec Docker : `docker compose up --build` (API sur le port 8000, tableau de bord sur le port 8080).

Variables utiles : `BANKLENS_CUSTOMERS` (taille de la banque, 5 000 par défaut) et `BANKLENS_SEED` (graine du simulateur).

## Structure

```
banklens/          ingestion, simulateur des sources, orchestrateur, modèles ML, export
transform/         projet dbt (staging, core, marts, ml, ops, tests, macros, seeds)
api/               API de scoring FastAPI
site/              tableau de bord statique (HTML, CSS, JS, ECharts)
orchestration/     DAG Airflow équivalent
tests/             tests pytest de bout en bout
docs/              dossier d'architecture PDF et captures
```

## Licence

MIT, Nirina Andriantsoa.
