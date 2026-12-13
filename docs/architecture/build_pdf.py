"""Génère le dossier d'architecture BankLens (A4 paysage) : HTML → PDF avec Google Chrome sans interface.

Les chiffres viennent de site/data/dashboard.json (produit par le pipeline) : le document reste cohérent avec le code.
    python docs/architecture/build_pdf.py
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = Path(__file__).resolve().parent
D = json.loads((ROOT / "site" / "data" / "dashboard.json").read_text())
K, ML, P = D["kpis"], D["ml"], D["platform"]
F, CR, CH, SEG, MO = ML["fraud"], ML["credit"], ML["churn"], ML["segments"], ML["monitoring"]
REPO = "github.com/andriantsoa777/banklens-data-platform"
SITE = "andriantsoa777.github.io/banklens-data-platform"


def n(v, d=0):
    s = f"{v:,.{d}f}".replace(",", " ").replace(".", ",")
    return s.replace(" ", " ")


def eur(v):
    if abs(v) >= 1e6:
        return f"{n(v / 1e6, 1)} M€"
    if abs(v) >= 1e4:
        return f"{n(v / 1e3)} k€"
    return f"{n(v)} €"


def pct(v, d=1):
    return f"{n(v, d)} %"


rows = lambda s: sum(t["rows"] or 0 for t in P["tables"] if t["schema"] == s)  # noqa: E731
ntab = lambda s: sum(1 for t in P["tables"] if t["schema"] == s)  # noqa: E731
files = sum(m["files"] for m in P["manifest"])
mb = sum(m["mb"] for m in P["manifest"])
dq = {r["check_name"]: r["rows"] for r in P["dq"]}
tasks = P["last_run"].get("tasks", [])
run_min = P["last_run"].get("seconds", 0) / 60
cp = CH["campaign"]

# ----------------------------------------------------------------------------------------------- schéma global
def box(x, y, w, h, title, sub="", fill="#ffffff", stroke="#d7deea", tc="#0b1220", sc="#5b6578", r=10, bold=True, fs=12.5):
    t = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}"/>'
    if sub:
        t += f'<text x="{x + 12}" y="{y + h / 2 - 3}" font-size="{fs}" font-weight="{600 if bold else 400}" fill="{tc}">{title}</text>'
        t += f'<text x="{x + 12}" y="{y + h / 2 + 13}" font-size="10.5" fill="{sc}">{sub}</text>'
    else:
        t += f'<text x="{x + 12}" y="{y + h / 2 + 4}" font-size="{fs}" font-weight="{600 if bold else 400}" fill="{tc}">{title}</text>'
    return t


def arrow(x1, y1, x2, y2, color="#9aa6bb", dash=""):
    return f'<path d="M{x1} {y1} C{(x1 + x2) / 2} {y1}, {(x1 + x2) / 2} {y2}, {x2} {y2}" fill="none" stroke="{color}" stroke-width="1.6" {dash} marker-end="url(#ah)"/>'


def layer(x, y, w, h, name, color, items, note):
    t = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" fill="{color}0f" stroke="{color}" stroke-opacity=".55"/>'
    t += f'<text x="{x + 14}" y="{y + 24}" font-size="13" font-weight="700" fill="{color}">{name}</text>'
    t += f'<text x="{x + 14}" y="{y + 40}" font-size="10" fill="#5b6578">{note}</text>'
    for i, it in enumerate(items):
        t += f'<rect x="{x + 10}" y="{y + 52 + i * 34}" width="{w - 20}" height="28" rx="7" fill="#fff" stroke="#e3e8f0"/>'
        t += f'<text x="{x + 20}" y="{y + 70 + i * 34}" font-size="10.5" fill="#0b1220" font-family="JetBrains Mono, monospace">{it}</text>'
    return t


src = [("Core banking", "CSV ; · clients, comptes, écritures"), ("Processeur monétique", "JSON Lines gzip · par jour"),
       ("Système de crédit", "Parquet · prêts, échéances"), ("CRM", "API REST paginée (curseur)"),
       ("Référentiel commerçants", "CSV · MDM"), ("BCE · Euribor 3 mois", "API publique · donnée réelle")]
svg = ['<svg viewBox="0 0 1180 540" xmlns="http://www.w3.org/2000/svg" font-family="Inter, sans-serif">',
       '<defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
       '<path d="M0 0L10 5L0 10z" fill="#9aa6bb"/></marker>'
       '<linearGradient id="gr" x1="0" x2="1"><stop offset="0" stop-color="#257de0"/><stop offset=".5" stop-color="#5b6cf0"/><stop offset="1" stop-color="#00a888"/></linearGradient></defs>']
svg.append('<rect x="160" y="8" width="1010" height="40" rx="10" fill="#0b1220"/>'
           '<text x="178" y="33" font-size="12.5" font-weight="600" fill="#fff">Orchestrateur (DAG Python · équivalent Airflow)</text>'
           f'<text x="520" y="33" font-size="11" fill="#a3aec4">{len(tasks)} tâches · dépendances · reprises · journal ops.pipeline_runs · complet < 3 min · incrémental ≈ {n(run_min, 1)} min</text>')
for i, (a, b) in enumerate(src):
    real = i == 5
    svg.append(box(10, 70 + i * 66, 190, 54, a, b, fill="#ecfbf6" if real else "#fff", stroke="#00a888" if real else "#d7deea"))
    svg.append(arrow(200, 97 + i * 66, 238, 262))
svg.append('<rect x="240" y="70" width="110" height="384" rx="14" fill="#f5f7fb" stroke="#c9d2e1" stroke-dasharray="4 4"/>'
           '<text x="295" y="98" font-size="12.5" font-weight="700" fill="#0b1220" text-anchor="middle">Atterrissage</text>'
           '<text x="295" y="116" font-size="10" fill="#5b6578" text-anchor="middle">data/landing</text>'
           '<text x="295" y="250" font-size="10.5" fill="#5b6578" text-anchor="middle">dépôt « SFTP »</text>'
           '<text x="295" y="266" font-size="10.5" fill="#5b6578" text-anchor="middle">--as-of date</text>'
           '<text x="295" y="282" font-size="10.5" fill="#5b6578" text-anchor="middle">(incrémental)</text>'
           f'<text x="295" y="420" font-size="16" font-weight="700" fill="#0b1220" text-anchor="middle">{n(files)}</text>'
           '<text x="295" y="436" font-size="10" fill="#5b6578" text-anchor="middle">fichiers</text>')
svg.append(arrow(350, 262, 372, 262))
svg.append(layer(374, 70, 170, 384, "BRONZE", "#b7791f", ["customers_raw", "accounts_raw", "movements_raw", "card_auth._raw", "card_disputes_raw",
                                                          "loans_raw", "crm_interact._raw", "ops.ingestion_manifest"], "brut · texte · traçable"))
svg.append(arrow(544, 262, 566, 262))
svg.append(layer(568, 70, 170, 384, "SILVER", "#5b6578", ["stg_customer_versions", "stg_card_authoriz.", "stg_movements", "stg_accounts", "stg_card_disputes",
                                                          "stg_loans / payments", "stg_crm_interactions", "quarantaine dq_issue"], "typé · dédoublonné · RGPD"))
svg.append(arrow(738, 262, 760, 262))
svg.append(layer(762, 70, 180, 384, "GOLD", "#d28e05", ["dim_customer_history", "dim_account / merchant", "fct_card_transactions", "fct_ledger", "fct_daily_balance",
                                                        "fct_loans", "mart_kpi_monthly", "mart_customer_360 …"], "étoile · SCD2 · marts"))
svg.append(arrow(942, 262, 964, 150))
svg.append(arrow(942, 262, 964, 380))
svg.append('<rect x="966" y="70" width="204" height="160" rx="14" fill="#f3f0fe" stroke="#6a4ce2" stroke-opacity=".55"/>'
           '<text x="980" y="94" font-size="13" font-weight="700" fill="#6a4ce2">ML · feature store</text>')
for i, (a, b) in enumerate([("Fraude carte", f"PR-AUC {n(F['test_metrics']['pr_auc'], 2)}"), ("Score de crédit", f"AUC {n(CR['oot_metrics']['roc_auc'], 2)}"),
                            ("Attrition 90 j", f"lift ×{n(CH['lift_top10'], 1)}"), ("Segmentation", f"k = {SEG['k']}")]):
    svg.append(f'<rect x="976" y="{104 + i * 30}" width="184" height="25" rx="6" fill="#fff" stroke="#e3e8f0"/>'
               f'<text x="986" y="{121 + i * 30}" font-size="10.5" fill="#0b1220">{a}</text>'
               f'<text x="1150" y="{121 + i * 30}" font-size="10.5" fill="#6a4ce2" text-anchor="end" font-weight="600">{b}</text>')
svg.append('<rect x="966" y="250" width="204" height="204" rx="14" fill="#eef5fe" stroke="#257de0" stroke-opacity=".55"/>'
           '<text x="980" y="274" font-size="13" font-weight="700" fill="#257de0">Restitution</text>')
for i, (a, b) in enumerate([("Tableau de bord", "GitHub Pages"), ("API de scoring", "FastAPI"), ("Registre", "versions · SHA-256"),
                            ("Surveillance", "PSI"), ("Scores réécrits", "ml.*_scores")]):
    svg.append(f'<rect x="976" y="{284 + i * 33}" width="184" height="27" rx="6" fill="#fff" stroke="#e3e8f0"/>'
               f'<text x="986" y="{302 + i * 33}" font-size="10.5" fill="#0b1220">{a}</text>'
               f'<text x="1150" y="{302 + i * 33}" font-size="10" fill="#5b6578" text-anchor="end">{b}</text>')
svg.append(arrow(1068, 230, 1068, 250))
svg.append('<rect x="160" y="478" width="1010" height="48" rx="10" fill="#f5f7fb" stroke="#d7deea"/>'
           '<text x="178" y="500" font-size="12.5" font-weight="600" fill="#0b1220">Qualité &amp; gouvernance, à chaque couche</text>'
           f'<text x="178" y="516" font-size="10.5" fill="#5b6578">contrats de données · manifeste SHA-256 · quarantaine · {P["tests"]["total"]} tests dbt (unicité, intégrité, rapprochements) · '
           'pseudonymisation · traçabilité fichier → ligne · dérive PSI</text>')
svg.append("</svg>")
ARCH_SVG = "".join(svg)

# ----------------------------------------------------------------------------------------------- modèle en étoile
def ent(x, y, w, name, cols, color):
    h = 30 + 17 * len(cols)
    t = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="#fff" stroke="{color}" stroke-width="1.4"/>'
    t += f'<rect x="{x}" y="{y}" width="{w}" height="26" rx="10" fill="{color}"/><rect x="{x}" y="{y + 14}" width="{w}" height="12" fill="{color}"/>'
    t += f'<text x="{x + 10}" y="{y + 18}" font-size="11.5" font-weight="700" fill="#fff" font-family="JetBrains Mono, monospace">{name}</text>'
    for i, c in enumerate(cols):
        t += f'<text x="{x + 10}" y="{y + 44 + i * 17}" font-size="10" fill="#0b1220" font-family="JetBrains Mono, monospace">{c}</text>'
    return t


def line(x1, y1, x2, y2):
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#b6c0d2" stroke-width="1.4" stroke-dasharray="5 4"/>'


STAR = ('<svg viewBox="0 0 1180 470" xmlns="http://www.w3.org/2000/svg" font-family="Inter, sans-serif">'
        + line(330, 120, 440, 190) + line(330, 330, 440, 260) + line(740, 190, 850, 110) + line(740, 250, 850, 300)
        + line(590, 120, 590, 60) + line(590, 330, 590, 380) + line(330, 350, 440, 400)
        + ent(40, 40, 290, "dim_customer_history (SCD2)", ["customer_sk  PK", "customer_id", "segment · région · emploi", "revenu mensuel · email_hash",
                                                         "valid_from · valid_to", "is_current · version"], "#d28e05")
        + ent(40, 270, 290, "dim_account", ["account_id  PK", "customer_id  FK", "product_type · card_id", "opened_at · closed_at · status",
                                          "overdraft_limit · opening_balance"], "#d28e05")
        + ent(440, 130, 300, "fct_card_transactions", ["event_id  PK   (incrémental)", "event_ts · event_date", "card_id · account_id · customer_id",
                                                       "merchant_id  FK · category", "amount · channel · status", "is_foreign · is_late_arrival"], "#257de0")
        + ent(440, 10, 300, "fct_card_fraud_labels", ["event_id  PK/FK · reported_at · delay"], "#257de0")
        + ent(440, 370, 300, "fct_ledger  ·  fct_daily_balance", ["grand livre unifié (core + carte)", "solde fin de journée : compte × jour"], "#257de0")
        + ent(850, 40, 290, "dim_merchant", ["merchant_id  PK", "category · mcc", "country · is_high_risk"], "#d28e05")
        + ent(850, 230, 290, "fct_loans  ·  fct_loan_installments", ["loan_id  PK · customer_id  FK", "principal · taux · durée · spread",
                                                                    "impayés consécutifs (îlots)", "default_date (90 j) · capital restant",
                                                                    "dim_date · stg_euribor (BCE)"], "#257de0")
        + "</svg>")


def page(num, kicker, title, body, dark=False):
    return f'''<section class="page{' dark' if dark else ''}">
  <header class="ph"><span class="num">{num:02d}</span><span class="kick">{kicker}</span><span class="brand">BankLens · dossier d'architecture</span></header>
  <h1>{title}</h1>
  {body}
  <footer class="pf"><span>{REPO}</span><span>{num:02d}</span></footer>
</section>'''


def kv_table(rows_, head=None, cls=""):
    h = "".join(f"<th>{x}</th>" for x in head) if head else ""
    b = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows_)
    return f'<table class="tbl {cls}">{"<thead><tr>" + h + "</tr></thead>" if h else ""}<tbody>{b}</tbody></table>'


manifest_by = {m["source"]: m for m in P["manifest"]}
LBL = {"card_authorizations": ("Processeur monétique", "JSON Lines gzip, 1 fichier / jour", "doublons de rejeu, arrivées tardives, montants manquants"),
       "movements": ("Core banking · écritures", "CSV « ; » décimale « , », 1 fichier / jour", "format français à convertir"),
       "accounts": ("Core banking · comptes", "CSV, photo complète mensuelle", "garder le dernier état connu"),
       "customers": ("Core banking · clients", "CSV, photo + deltas INSERT/UPDATE", "doublons, régions mal saisies, dates JJ/MM/AAAA, revenus vides, PII"),
       "loan_payments": ("Système de crédit · échéances", "Parquet mensuel", "impayés à détecter"),
       "loans": ("Système de crédit · prêts", "Parquet mensuel", "typé à l'origine"),
       "crm_interactions": ("CRM", "API REST paginée (curseur)", "pagination, valeurs « None »"),
       "card_disputes": ("Back-office litiges", "CSV mensuel", "étiquette fraude connue en retard ; litiges orphelins"),
       "merchants": ("Référentiel commerçants", "CSV", "référentiel de jointure")}
src_rows = [[f"<b>{LBL[k][0]}</b>", LBL[k][1], n(manifest_by[k]["files"]), n(manifest_by[k]["rows"]), LBL[k][2]] for k in LBL if k in manifest_by]
src_rows.append(["<b>BCE · Euribor 3 mois</b>", "API publique CSV (réelle), cache versionné", "1", n(next((t['rows'] for t in P['tables'] if t['name'] == 'ecb_euribor_raw'), 0)),
                 "panne réseau → cache, le pipeline continue"])

fo, ro = F["model_ops"], F["rule_ops"]
lift = CH["lift_top10"]
personas = ", ".join(f"{p['persona']} ({pct(p['share_pct'], 0)})" for p in SEG["personas"])
iv_top = ", ".join(v["label"].lower() for v in CR["information_value"][:3])
by_grade = " · ".join(f"{g['grade']} {pct(g['default_rate_pct'], 1)}" for g in CR["by_grade"])

PAGES = []
PAGES.append(f'''<section class="page cover">
  <div class="cv-top"><svg viewBox="0 0 40 40" width="46" height="46"><defs><linearGradient id="lg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#338ced"/><stop offset=".5" stop-color="#5b6cf0"/><stop offset="1" stop-color="#00a888"/></linearGradient></defs>
  <rect x="1" y="1" width="38" height="38" rx="11" fill="#0d1424" stroke="url(#lg)" stroke-opacity=".7"/><circle cx="18" cy="18" r="9" fill="none" stroke="url(#lg)" stroke-width="2.6"/><path d="M24.5 24.5 31 31" stroke="url(#lg)" stroke-width="3" stroke-linecap="round"/><path d="M13.5 20.5v-3M18 20.5v-6M22.5 20.5v-4" stroke="#e8edf7" stroke-width="2" stroke-linecap="round"/></svg>
  <span>BankLens</span></div>
  <div class="cv-kicker">Dossier d'architecture · décembre 2026</div>
  <h1 class="cv-title">Une plateforme de données bancaires,<br><em>de la source à la décision.</em></h1>
  <p class="cv-sub">Ingénierie des données, analyse et data science réunies sur un même socle : cinq systèmes sources d'une banque de détail,
  une architecture médaillon testée, des indicateurs de direction et quatre modèles en production, rejoués de bout en bout par un orchestrateur.</p>
  <div class="cv-pillars">
    <div><b style="color:#5fa8f2">Data Engineering</b><span>{n(files)} fichiers · {n(rows("bronze") + rows("silver") + rows("gold"))} lignes · {P["models_built"]} modèles dbt · {P["tests"]["total"]} tests</span></div>
    <div><b style="color:#f0c060">Data Analysis</b><span>PNB, dépôts, cohortes, RFM, millésimes de crédit, vue client 360°</span></div>
    <div><b style="color:#b8acf6">Data Science</b><span>fraude PR-AUC {n(F["test_metrics"]["pr_auc"], 2)} · crédit AUC {n(CR["oot_metrics"]["roc_auc"], 2)} · attrition lift ×{n(lift, 1)}</span></div>
  </div>
  <div class="cv-foot"><span>Nirina Andriantsoa</span><span>{REPO}</span><span>Tableau de bord : {SITE}</span></div>
</section>''')

PAGES.append(page(1, "Synthèse", "Le projet en une page", f'''
<div class="cols3">
  <div class="card"><h3>Le problème</h3><p>Une banque de détail dispose de données dispersées dans des systèmes qui ne se parlent pas :
  core banking, monétique, crédit, CRM. Les formats diffèrent, les fichiers arrivent en retard ou en double, la fraude n'est connue que des
  semaines après le paiement, et les données personnelles ne doivent pas circuler.</p>
  <h3>Ce que fait BankLens</h3><p>Il récupère ces données, les fiabilise couche par couche, les modélise pour l'analyse, puis entraîne,
  sert et surveille des modèles qui répondent à trois questions métier : <b>qui fraude ?</b> <b>qui ne remboursera pas ?</b> <b>qui va partir ?</b></p></div>
  <div class="card"><h3>Résultats</h3>
  {kv_table([["Fraude carte", f"{pct(100 * fo['recall'], 0)} des fraudes détectées, {n(fo['alerts_per_day'], 1)} alertes / jour"],
             ["…contre la règle métier", f"{pct(100 * ro['recall'], 0)} détectées, {n(ro['alerts_per_day'], 0)} alertes / jour"],
             ["Économie sur 3 mois de test", eur(F["savings_vs_rule_eur"]) + " vs règle"],
             ["Score de crédit", f"AUC {n(CR['oot_metrics']['roc_auc'], 2)} hors période ; défaut {pct(CR['by_grade'][0]['default_rate_pct'])} en A, {pct(CR['by_grade'][-1]['default_rate_pct'])} en E"],
             ["Attrition", f"top 10 % = {pct(CH['capture_top10_pct'], 0)} des départs (lift ×{n(lift, 1)})"],
             ["Campagne optimale", f"top {n(cp['optimal_depth_pct'])} % → +{eur(cp['net_gain_eur'])} net"],
             ["Qualité", f"{P['tests']['pass']} tests réussis, {P['tests']['warn']} avertissement, 0 échec"],
             ["Exécution", f"< 3 min de bout en bout, {len(tasks)} tâches ; incrémental ≈ {n(run_min, 1)} min"]])}</div>
  <div class="card"><h3>Pile technique</h3>
  {kv_table([["Langage", "Python 3.12–3.13, SQL"], ["Entrepôt", "DuckDB (colonnes, local)"], ["Transformation", "dbt-core + dbt-duckdb"],
             ["Ingestion", "Python, contrats YAML, SHA-256"], ["Data science", "scikit-learn (boosting, logistique, K-means)"],
             ["Service", "FastAPI · uvicorn"], ["Restitution", "HTML/JS + ECharts, GitHub Pages"],
             ["Industrialisation", "Makefile, Docker, GitHub Actions, DAG Airflow"]])}
  <p class="note">100 % gratuit et local : le même code se transpose au cloud (voir page 11).</p></div>
</div>
<div class="banner"><b>Données :</b> les systèmes de la banque sont <b>simulés</b> (secret bancaire, RGPD) avec leurs défauts réels ;
l'<b>Euribor 3 mois</b> est récupéré en direct sur l'API de la <b>Banque centrale européenne</b> et fixe le taux des prêts.
Le simulateur produit {n(K["customers_total"])} clients, {n(manifest_by["card_authorizations"]["rows"])} autorisations carte et {n(manifest_by["movements"]["rows"])} écritures sur 23 mois.</div>'''))

PAGES.append(page(2, "Vue d'ensemble", "Architecture de bout en bout", f'''<div class="fig">{ARCH_SVG}</div>
<div class="cols3 small">
  <div><b>Pourquoi des couches ?</b> Chaque couche a un contrat clair : bronze garde la preuve (rien n'est perdu ni interprété), silver garantit
  la qualité technique, gold porte le sens métier. Un bug se localise et se rejoue sans retoucher aux sources.</div>
  <div><b>Pourquoi DuckDB + dbt ?</b> Moteur colonnes rapide et gratuit, SQL versionné, testé et documenté avec dbt ; la logique est
  identique sur Snowflake, BigQuery ou Databricks : seul le profil de connexion change.</div>
  <div><b>Pourquoi un orchestrateur ?</b> Dépendances explicites, reprises automatiques sur les tâches réseau, arrêt de la chaîne au premier
  test bloquant, journal de chaque exécution en base. Le DAG est fourni aussi pour Airflow.</div>
</div>'''))

PAGES.append(page(3, "Data engineering · ingestion", "Récupérer les données des systèmes sources", f'''
{kv_table(src_rows, ["Source", "Format livré", "Fichiers", "Lignes", "Difficulté traitée"], "src")}
<div class="cols4">
  <div class="card mini"><h4>Contrats de données</h4><p>Chaque source déclare ses colonnes obligatoires (YAML). Un fichier non conforme part en
  <b>quarantaine</b> avec la cause, sans bloquer les autres.</p></div>
  <div class="card mini"><h4>Idempotence</h4><p>Le <b>manifeste</b> enregistre chemin + SHA-256 + lignes. Relancer ne recharge rien ;
  un fichier modifié est détecté et rechargé comme nouvelle version.</p></div>
  <div class="card mini"><h4>Incrémental</h4><p>Seuls les nouveaux fichiers sont lus. <span class="mono">--as-of</span> simule l'arrivée jour après
  jour ; <span class="mono">make incremental</span> charge jusqu'en juin puis reprend.</p></div>
  <div class="card mini"><h4>Traçabilité</h4><p>Chaque ligne bronze porte <span class="mono">_source_file</span>, <span class="mono">_batch_id</span>,
  <span class="mono">_ingested_at</span> : on remonte de tout indicateur jusqu'au fichier d'origine.</p></div>
</div>'''))

PAGES.append(page(4, "Data engineering · transformation", "Le modèle de données (gold)", f'''<div class="fig">{STAR}</div>
<div class="cols3 small">
  <div><b>Historique client (SCD type 2).</b> Une nouvelle version n'est créée que si un attribut change vraiment (empreinte MD5) ;
  un prêt est joint au segment du client <i>à la date de l'octroi</i>, pas à celui d'aujourd'hui.</div>
  <div><b>Faits incrémentaux.</b> <span class="mono">fct_card_transactions</span> ne traite que les lignes nouvellement ingérées.
  Les étiquettes de fraude, connues des semaines plus tard, vivent dans une table séparée : pas besoin de réécrire l'historique.</div>
  <div><b>Soldes reconstitués.</b> {n(dq.get("Jours-comptes de solde reconstitués", 0))} soldes quotidiens recalculés depuis le grand livre ;
  un test vérifie au centime près que le dernier solde = ouverture + somme des écritures.</div>
</div>'''))

dq_rows = [[r["domain"], r["check_name"], n(r["rows"]), {"fixed": "corrigé", "quarantine": "quarantaine", "warning": "à suivre", "info": "info"}.get(r["level"], r["level"])]
           for r in P["dq"] if r["level"] != "info"]
PAGES.append(page(5, "Data engineering · qualité", "Qualité, sécurité et gouvernance", f'''
<div class="cols2">
  <div>{kv_table(dq_rows, ["Domaine", "Ce que le pipeline a traité", "Lignes", "Action"])}
  <p class="note">Le litige « orphelin » vise une transaction écartée : le test est en <b>avertissement</b> (suivi) et non bloquant, un choix assumé.</p></div>
  <div>
    <div class="card mini"><h4>{P["tests"]["total"]} tests dbt à chaque build</h4><p>Unicité et non-nullité des clés, intégrité référentielle,
    valeurs admises, et contrôles métier écrits en SQL : rapprochement carte ↔ grand livre, soldes ↔ écritures, non-chevauchement SCD2,
    cohérence des défauts, aucun événement dans le futur. Un échec <b>arrête</b> la chaîne avant que les modèles ne consomment des données fausses.</p></div>
    <div class="card mini"><h4>RGPD par conception</h4><p>Nom, prénom et téléphone ne quittent jamais la couche bronze ; l'e-mail devient une empreinte
    SHA-256 (rapprochements possibles, identité illisible). Un test automatisé vérifie qu'aucune colonne personnelle n'existe en silver, gold ou ml.</p></div>
    <div class="card mini"><h4>Observabilité</h4><p>Journal des exécutions (<span class="mono">ops.pipeline_runs</span>, <span class="mono">ops.task_runs</span>),
    manifeste d'ingestion, table <span class="mono">ops_data_quality</span>, résultats dbt exportés et affichés dans l'onglet « Plateforme ».</p></div>
  </div>
</div>'''))

PAGES.append(page(6, "Data analysis", "Des tables à la décision", f'''
<div class="cols3">
  <div class="card"><h3>Pilotage de la banque</h3><p><span class="mono">mart_kpi_monthly</span> : clients actifs, dépôts, conquête, attrition,
  volume carte, PNB décomposé (frais, agios, interchange, marge d'intérêt).</p>
  {kv_table([["Clients actifs", n(K["customers_active"])], ["Encours de dépôts", eur(K["deposits"])], ["PNB 12 mois", eur(K["nbi_12m"])],
             ["Attrition annuelle", pct(K["churn_rate_12m_pct"])], ["Pertes de fraude", f"{n(K['fraud_loss_bps'], 1)} pb du volume"]])}</div>
  <div class="card"><h3>Comprendre les clients</h3><p><b>Cohortes</b> : rétention par trimestre d'entrée. <b>RFM</b> : récence, fréquence,
  montant en 6 segments actionnables. <b>Vue 360°</b> : une ligne par client pour le conseiller (produits, soldes, comportement, scores).</p>
  <p><b>Fraude</b> : concentrée la nuit (0 h – 5 h), sur l'e-commerce, l'électronique et le voyage ; une fraude est déclarée en moyenne
  {n(sum(d["days"] * d["n"] for d in D["label_delay"]) / max(sum(d["n"] for d in D["label_delay"]), 1), 0)} jours après le paiement.</p></div>
  <div class="card"><h3>Risque de crédit</h3><p><b>Millésimes</b> : défaut cumulé par trimestre d'octroi et ancienneté, en ne gardant que les
  points où tout le trimestre est observable (sinon la composition biaise la courbe). <b>Taux</b> : taux client comparé à l'Euribor réel de la BCE.</p>
  {kv_table([["Prêts", n(K["loans"])], ["Production", eur(K["loan_production"])], ["Encours", eur(K["loan_outstanding"])],
             ["Défaut à 9 mois", pct(CR["default_rate_pct"])]])}</div>
</div>
<div class="banner">Chaque chiffre du tableau de bord est une requête SQL versionnée dans dbt, testée, et rejouée à chaque exécution :
<b>pas de chiffre « à la main »</b>.</div>'''))

PAGES.append(page(7, "Data science · fraude", "Détecter la fraude carte en temps réel", f'''
<div class="cols2">
  <div>
    <div class="card mini"><h4>Variables sans fuite du futur</h4><p>Pour chaque paiement, des fenêtres glissantes SQL qui s'arrêtent <i>avant</i> l'événement :
    nombre de paiements dans l'heure et sur 24 h, montant comparé au panier moyen des 90 jours, nouveau commerçant, nouveau pays, paiements à l'étranger récents, heure.</p></div>
    <div class="card mini"><h4>Découpage temporel et étiquettes mûres</h4><p>Entraînement sur avril 2025 → avril 2026 (les 3 premiers mois servent à « remplir » les fenêtres de 90 jours),
    validation mai → juillet, test août → octobre. Le dernier mois est exclu : ses fraudes ne sont pas encore déclarées.</p></div>
    <div class="card mini"><h4>Seuil choisi par le coût</h4><p>Une fraude manquée coûte son montant, une alerte coûte 5 € de traitement :
    le seuil minimise ce coût total sur la validation, puis il est figé et mesuré sur le test.</p></div>
  </div>
  <div>
    {kv_table([["Modèle", "Gradient boosting (HistGradientBoosting)"], ["Taux de fraude", pct(100 * F["test_metrics"]["base_rate"], 3)],
               ["PR-AUC · ROC-AUC (test)", f"{n(F['test_metrics']['pr_auc'], 3)} · {n(F['test_metrics']['roc_auc'], 3)}"]])}
    {kv_table([["Fraudes détectées", pct(100 * fo["recall"], 0), pct(100 * ro["recall"], 0)],
               ["Montant fraudé détecté", pct(fo["fraud_amount_caught_pct"], 0), pct(ro["fraud_amount_caught_pct"], 0)],
               ["Précision des alertes", pct(100 * fo["precision"], 1), pct(100 * ro["precision"], 1)],
               ["Alertes par jour", n(fo["alerts_per_day"], 1), n(ro["alerts_per_day"], 0)],
               ["Coût total sur 3 mois", eur(fo["cost_eur"]), eur(ro["cost_eur"])]], ["", "Modèle", "Règle métier"], "cmp")}
    <p class="note">Signaux les plus utiles (perte de PR-AUC quand on les brouille) : {", ".join(f["feature"] for f in F["feature_importance"][:5])}.</p>
  </div>
</div>'''))

sc_top = [r for r in CR["scorecard"] if r["variable"] == CR["information_value"][0]["variable"]][:5]
PAGES.append(page(8, "Data science · crédit, attrition, segmentation", "Décider qui financer, qui retenir, comment parler à chacun", f'''
<div class="cols3">
  <div class="card"><h3>Score de crédit</h3><p>Grille de score <b>WoE + régression logistique</b>, convertie en points (600 points = 30 bons payeurs pour 1 défaut,
  +40 points = risque divisé par 2). Variables observables <i>au moment de la demande</i> : profil à la date d'octroi (SCD2) et comportement bancaire des 90 jours précédents.</p>
  {kv_table([["AUC hors période", n(CR["oot_metrics"]["roc_auc"], 3)], ["Validation croisée 5×3", f"{n(CR['cv_auc_mean'], 3)} ± {n(CR['cv_auc_std'], 3)}"],
             ["Challenger boosting", n(CR["challenger_gbm_oot"]["roc_auc"], 3)], ["Ancienne note interne", n(CR["legacy_grade_oot"]["roc_auc"], 3)],
             ["Défaut par classe", by_grade]])}
  <p class="note">Variables les plus discriminantes : {iv_top}. Le boosting ne fait pas mieux : la grille, explicable au client et au régulateur, est retenue.</p></div>
  <div class="card"><h3>Attrition à 90 jours</h3><p>Photos mensuelles des clients actifs, cible « clôture de tous les comptes dans 90 jours », test sur les photos récentes.</p>
  {kv_table([["AUC (test)", n(CH["test_metrics"]["roc_auc"], 3)], ["Départs captés, top 10 %", pct(CH["capture_top10_pct"], 0)], ["Lift top 10 %", f"×{n(lift, 1)}"]])}
  <p><b>Décision :</b> la profondeur de ciblage est optimisée par le gain net (valeur client sur 3 ans, 30 % de rétention, 15 € par contact) :
  contacter le <b>top {n(cp["optimal_depth_pct"])} %</b> ({n(cp["customers_called"])} clients) rapporte <b>+{eur(cp["net_gain_eur"])}</b> ; au-delà, chaque contact coûte plus qu'il ne rapporte.</p></div>
  <div class="card"><h3>Segmentation</h3><p>K-means sur 11 variables de comportement (revenus, dépenses, épargne, e-commerce, ancienneté…), k choisi par
  silhouette entre 4 et 6, valeurs manquantes remplacées par la médiane.</p>
  <p><b>{SEG["k"]} personas :</b> {personas}.</p>
  <p class="note">Les personas nomment automatiquement chaque groupe d'après ses écarts à la moyenne, pour un usage direct par le marketing.</p></div>
</div>'''))

PAGES.append(page(9, "MLOps · industrialisation", "Mettre les modèles en production et les surveiller", f'''
<div class="cols2">
  <div>
    {kv_table([[f"<b>{k}</b>", v["version"], v["sha256_12"], (v.get("headline") or "").replace(".", ",")] for k, v in P["registry"].items()],
              ["Modèle", "Version champion", "Empreinte", "Métrique"], "reg")}
    <div class="card mini"><h4>Registre</h4><p>Chaque entraînement produit un artefact versionné (horodatage + SHA-256), ses métriques, ses variables
    et son seuil ; la version précédente est historisée. L'API charge toujours le champion.</p></div>
    <div class="card mini"><h4>Surveillance (PSI)</h4><p>Distribution de chaque variable et du score : période d'entraînement contre dernier mois.
    PSI du score = {n(MO["score_psi"], 3)} ({MO["score_status"]}). La part e-commerce progresse ; le modèle l'absorbe. Seuil de réentraînement : 0,25.</p></div>
  </div>
  <div>
    <div class="code">POST /score/fraud   → probabilité, décision, signaux explicatifs
POST /score/credit  → score, classe A–E, PD 9 mois, points par variable
GET  /customers/{{id}} → vue 360° + score d'attrition + persona
GET  /models        → registre (versions, métriques)
GET  /health</div>
    <div class="card mini"><h4>Industrialisation</h4><p><b>Makefile</b> (install, run, test, api, site) · <b>Docker</b> (l'image exécute le pipeline au build et sert l'API)
    · <b>GitHub Actions</b> : lint, 13 tests de bout en bout sur une petite banque simulée, pipeline complet, publication du tableau de bord sur GitHub Pages.</p></div>
    <div class="card mini"><h4>Tests automatisés</h4><p>Idempotence de l'ingestion, quarantaine d'un fichier non conforme, absence de données personnelles,
    suppression des doublons, SCD2, rapprochement comptable, registre, export, API (un paiement risqué score plus haut qu'un paiement banal).</p></div>
  </div>
</div>'''))

PAGES.append(page(10, "Choix et compromis", "Pourquoi ces choix, et leurs limites", kv_table([
    ["Données simulées", "Secret bancaire et RGPD interdisent les vraies données ; le simulateur reproduit formats, défauts et mécanismes causaux.",
     "Les performances des modèles dépendent du simulateur : la démarche est le livrable, pas l'AUC."],
    ["DuckDB local", "Gratuit, rapide, zéro infrastructure, SQL standard.", "Un seul écrivain : en production, entrepôt cloud (Snowflake, BigQuery…)."],
    ["Orchestrateur maison", "Lisible, testable, aucune dépendance ; DAG Airflow fourni.", "Pas d'ordonnancement ni d'alerting : rôle d'Airflow en production."],
    ["Grille de score", "Explicable, auditable, standard réglementaire ; le boosting ne fait pas mieux ici.", "Pas d'inférence des refus : seuls les prêts accordés sont observés."],
    ["Seuil fraude au coût", "Aligné sur une perte réelle plutôt qu'une métrique abstraite.", "Coût d'une alerte fixé à 5 € : à calibrer avec les équipes."],
    ["Labels fraude séparés", "Le fait reste incrémental ; les étiquettes tardives se joignent sans réécriture.", "Fraudes non contestées invisibles (bruit d'étiquette)."],
    ["Export statique", "Tableau de bord sans serveur, publiable gratuitement, lisible hors ligne.", "Rafraîchi à chaque exécution, pas en temps réel."],
], ["Choix", "Pourquoi", "Limite assumée"], "choices")))

PAGES.append(page(11, "Passage à l'échelle", "Du poste de travail au cloud", f'''
{kv_table([
    ["Zone d'atterrissage", "data/landing", "Amazon S3", "Cloud Storage", "ADLS Gen2"],
    ["Entrepôt", "DuckDB", "Redshift / Snowflake", "BigQuery", "Synapse / Databricks"],
    ["Transformation", "dbt-core", "dbt (adapter cloud)", "dbt (BigQuery)", "dbt (Databricks)"],
    ["Orchestration", "DAG Python", "MWAA (Airflow)", "Cloud Composer", "Data Factory / Airflow"],
    ["Flux carte", "fichiers par jour", "Kinesis / MSK", "Pub/Sub", "Event Hubs"],
    ["Registre ML", "registry.json", "SageMaker / MLflow", "Vertex AI", "Azure ML / MLflow"],
    ["API de scoring", "FastAPI local", "ECS / Lambda", "Cloud Run", "Container Apps"],
    ["Restitution", "GitHub Pages", "QuickSight", "Looker", "Power BI"],
    ["Secrets & accès", "—", "IAM, KMS", "IAM, Secret Manager", "Entra ID, Key Vault"],
], ["Brique", "Ici (gratuit)", "AWS", "GCP", "Azure"], "cloud")}
<div class="cols3 small">
  <div><b>Ce qui ne change pas :</b> le SQL dbt, les tests, les contrats de données, le code des modèles et de l'API.</div>
  <div><b>Ce qui change :</b> le profil de connexion dbt, l'emplacement des fichiers, l'ordonnanceur et le déploiement de l'API.</div>
  <div><b>Prochaines étapes :</b> flux carte en streaming (scoring à l'autorisation), MLflow, tests de dérive en CI, catalogue de données.</div>
</div>'''))

PAGES.append(page(12, "Pour l'entretien", "Le pitch en deux minutes, et les questions probables", f'''
<div class="cols2">
  <div class="card"><h3>Pitch (2 minutes)</h3>
  <p>« BankLens reproduit le système de données d'une banque de détail. <b>Côté data engineering</b>, je récupère six sources dans leurs formats réels :
  CSV français du core banking, flux carte JSON quotidien, Parquet du crédit, API paginée du CRM et l'Euribor réel de la BCE.
  L'ingestion est idempotente grâce à un manifeste SHA-256, les fichiers non conformes partent en quarantaine, puis dbt construit
  une architecture médaillon : {P["models_built"]} modèles, {P["tests"]["total"]} tests, historique client en SCD2 et faits incrémentaux.</p>
  <p><b>Côté analyse</b>, les marts donnent à la direction le PNB, les dépôts, l'attrition, les cohortes, le RFM et les millésimes de crédit,
  tous recalculés et testés à chaque exécution.</p>
  <p><b>Côté data science</b>, quatre modèles : la fraude détecte {pct(100 * fo["recall"], 0)} des fraudes avec trois fois moins d'alertes que la règle actuelle ;
  la grille de score de crédit atteint une AUC de {n(CR["oot_metrics"]["roc_auc"], 2)} hors période et reste explicable ; le modèle d'attrition, combiné à un calcul
  de rentabilité, dit combien de clients appeler ; et une segmentation en {SEG["k"]} personas.</p>
  <p>Tout est orchestré, testé en CI, servi par une API et surveillé par PSI. Le code se transpose tel quel au cloud. »</p></div>
  <div>
  {kv_table([
    ["Pourquoi des données simulées ?", "Le secret bancaire l'impose. J'ai simulé les défauts réels (doublons, retards, formats) pour prouver que le pipeline les traite ; seul l'Euribor est réel."],
    ["Comment évitez-vous la fuite de données ?", "Fenêtres SQL arrêtées avant l'événement, découpage temporel, étiquettes de fraude mûres, variables crédit prises à la date d'octroi grâce au SCD2."],
    ["Pourquoi pas l'AUC du boosting pour le crédit ?", f"Il ne fait pas mieux ({n(CR['challenger_gbm_oot']['roc_auc'], 3)}) et la grille est explicable au client et au régulateur."],
    ["Que se passe-t-il si un fichier est faux ?", "Quarantaine avec la cause, les autres sources passent ; un test dbt bloquant arrête la chaîne avant les modèles."],
    ["Et si le volume est multiplié par 100 ?", "Même SQL dbt sur un entrepôt cloud, flux carte en streaming, Airflow pour l'ordonnancement (page 11)."],
    ["Comment savez-vous qu'un modèle dérive ?", f"PSI par variable et sur le score chaque mois ; aujourd'hui {n(MO['score_psi'], 3)}, réentraînement au-delà de 0,25."],
  ], ["Question", "Réponse courte"], "qa")}
  </div>
</div>'''))

HTML = f'''<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><title>BankLens · Dossier d'architecture</title>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Instrument+Serif:ital@0;1&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
<style>
@page {{ size: A4 landscape; margin: 0; }}
* {{ box-sizing: border-box; }}
body {{ margin: 0; font-family: Inter, system-ui, sans-serif; color: #0b1220; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
.page {{ width: 297mm; height: 210mm; padding: 12mm 15mm 14mm; position: relative; overflow: hidden; page-break-after: always; background: #fff; }}
.page:last-child {{ page-break-after: auto; }}
.ph {{ display: flex; align-items: center; gap: 10px; font-size: 9.5pt; color: #5b6578; letter-spacing: .04em; }}
.ph .num {{ font-weight: 700; color: #fff; background: linear-gradient(135deg,#257de0,#00a888); border-radius: 6px; padding: 2px 7px; font-size: 9pt; }}
.ph .kick {{ text-transform: uppercase; letter-spacing: .12em; font-size: 8.5pt; }}
.ph .brand {{ margin-left: auto; }}
h1 {{ font-family: "Instrument Serif", Georgia, serif; font-weight: 400; font-size: 27pt; margin: 5mm 0 5mm; letter-spacing: -.01em; }}
h3 {{ font-size: 11.5pt; margin: 0 0 6px; }}
h4 {{ font-size: 10pt; margin: 0 0 4px; }}
p {{ font-size: 9.6pt; line-height: 1.5; margin: 0 0 7px; color: #2a3346; }}
.pf {{ position: absolute; bottom: 7mm; left: 15mm; right: 15mm; display: flex; justify-content: space-between; font-size: 8pt; color: #8a94a8; border-top: 1px solid #e3e8f0; padding-top: 3mm; }}
.cols2 {{ display: grid; grid-template-columns: 1.15fr 1fr; gap: 6mm; }}
.cols3 {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 5mm; }}
.cols4 {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 4mm; margin-top: 5mm; }}
.small {{ font-size: 9pt; line-height: 1.5; color: #2a3346; margin-top: 3mm; }}
.card {{ border: 1px solid #e3e8f0; border-radius: 12px; padding: 4.5mm; background: #fbfcfe; }}
.card.mini {{ padding: 3.5mm 4mm; margin-bottom: 3.5mm; }}
.card.mini p {{ font-size: 9pt; margin: 0; }}
.tbl {{ width: 100%; border-collapse: collapse; font-size: 9pt; margin: 0 0 4mm; }}
.tbl th {{ text-align: left; font-size: 7.8pt; text-transform: uppercase; letter-spacing: .07em; color: #5b6578; font-weight: 600; padding: 5px 7px; border-bottom: 1.5px solid #c9d2e1; }}
.tbl td {{ padding: 5px 7px; border-bottom: 1px solid #edf1f6; vertical-align: top; color: #1c2436; }}
.tbl td:first-child {{ color: #0b1220; }}
.tbl.src td:nth-child(3), .tbl.src td:nth-child(4) {{ text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }}
.tbl.cmp td:nth-child(2) {{ font-weight: 700; color: #0a7f45; }}
.tbl.choices td {{ padding: 8px 9px; font-size: 9.4pt; }}
.tbl.choices td:first-child {{ font-weight: 700; width: 17%; }}
.tbl.cloud td:first-child, .tbl.qa td:first-child {{ font-weight: 600; }}
.tbl.qa td {{ font-size: 8.8pt; line-height: 1.45; }}
.tbl.qa td:first-child {{ width: 34%; }}
.tbl.cloud td:nth-child(2) {{ color: #257de0; font-weight: 600; }}
.tbl.reg td:nth-child(2), .tbl.reg td:nth-child(3) {{ font-family: "JetBrains Mono", monospace; font-size: 8pt; color: #5b6578; }}
.note {{ font-size: 8.6pt; color: #5b6578; }}
.banner {{ margin-top: 5mm; padding: 3.5mm 5mm; border-radius: 10px; background: linear-gradient(90deg,#eef5fe,#ecfbf6); border: 1px solid #cfe3fb; font-size: 9.4pt; line-height: 1.5; }}
.fig {{ border: 1px solid #e3e8f0; border-radius: 14px; padding: 3mm; background: #fcfdff; }}
.fig svg {{ width: 100%; height: auto; display: block; }}
.mono {{ font-family: "JetBrains Mono", monospace; font-size: 8.6pt; background: #f1f4f9; padding: 0 3px; border-radius: 3px; }}
.code {{ font-family: "JetBrains Mono", monospace; font-size: 8.6pt; white-space: pre; background: #0b1220; color: #cfe0ff; border-radius: 10px; padding: 4mm; margin-bottom: 4mm; line-height: 1.7; }}
.cover {{ background: radial-gradient(900px 500px at 90% 0%, rgba(0,168,136,.28), transparent 60%), radial-gradient(800px 500px at 0% 100%, rgba(51,140,237,.32), transparent 60%), #070b14; color: #e8edf7; padding: 18mm 20mm; }}
.cv-top {{ display: flex; align-items: center; gap: 12px; font-weight: 700; font-size: 17pt; }}
.cv-kicker {{ margin-top: 22mm; text-transform: uppercase; letter-spacing: .16em; font-size: 9.5pt; color: #8fa0bd; }}
.cv-title {{ font-family: "Instrument Serif", Georgia, serif; font-weight: 400; font-size: 46pt; line-height: 1.04; margin: 5mm 0 6mm; color: #fff; }}
.cv-title em {{ color: #8fb8f7; }}
.cv-sub {{ max-width: 205mm; font-size: 12pt; line-height: 1.55; color: #b4c0d6; }}
.cv-pillars {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 5mm; margin-top: 12mm; }}
.cv-pillars div {{ border: 1px solid rgba(148,163,200,.25); border-radius: 12px; padding: 4mm 5mm; background: rgba(255,255,255,.03); }}
.cv-pillars b {{ display: block; font-size: 11pt; margin-bottom: 4px; }}
.cv-pillars span {{ font-size: 9.6pt; color: #b4c0d6; line-height: 1.5; }}
.cv-foot {{ position: absolute; bottom: 14mm; left: 20mm; right: 20mm; display: flex; justify-content: space-between; font-size: 9.5pt; color: #8fa0bd; border-top: 1px solid rgba(148,163,200,.2); padding-top: 4mm; }}
</style></head><body>{"".join(PAGES)}</body></html>'''


def main() -> int:
    html = OUT_DIR / "architecture.html"
    html.write_text(HTML, encoding="utf-8")
    pdf = OUT_DIR / "BankLens_Architecture.pdf"
    chrome = next((c for c in ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", shutil.which("google-chrome"),
                               shutil.which("chromium"), shutil.which("chromium-browser")] if c and Path(c).exists()), None)
    if not chrome:
        print("Google Chrome introuvable : HTML écrit dans", html)
        return 1
    subprocess.run([chrome, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", "--virtual-time-budget=8000",
                    f"--print-to-pdf={pdf}", html.as_uri()], check=True, capture_output=True)
    site_copy = ROOT / "site" / "architecture"
    site_copy.mkdir(exist_ok=True)
    shutil.copy2(pdf, site_copy / pdf.name)
    print(f"PDF : {pdf} ({pdf.stat().st_size // 1024} Ko)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
