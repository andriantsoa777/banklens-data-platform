PY ?= .venv/bin/python
CUSTOMERS ?= 5000

.PHONY: help install run incremental test lint api site docs clean
help:
	@echo "make install      environnement virtuel + dépendances"
	@echo "make run          pipeline complet : sources → bronze → dbt (silver/gold/ml) → modèles → tableau de bord"
	@echo "make incremental  démonstration : chargement jusqu'au 30/06/2026 puis reprise jusqu'au 30/11/2026"
	@echo "make test         tests (petite banque simulée de bout en bout) · make lint"
	@echo "make api          API de scoring sur http://localhost:8000/docs"
	@echo "make site         tableau de bord sur http://localhost:8080"
	@echo "make docs         régénère le PDF d'architecture (Google Chrome requis)"

install:
	python3 -m venv .venv && .venv/bin/pip install -q --upgrade pip && .venv/bin/pip install -q -r requirements-dev.txt

run:
	BANKLENS_CUSTOMERS=$(CUSTOMERS) $(PY) -m banklens run --resimulate

incremental:
	BANKLENS_CUSTOMERS=$(CUSTOMERS) $(PY) -m banklens run --resimulate --as-of 2026-06-30 --only extract_ecb simulate_sources land_files ingest_bronze dbt_build
	BANKLENS_CUSTOMERS=$(CUSTOMERS) $(PY) -m banklens run

test:
	$(PY) -m pytest -q

lint:
	.venv/bin/ruff check .

api:
	.venv/bin/uvicorn api.main:app --reload --port 8000

site:
	cd site && python3 -m http.server 8080

docs:
	$(PY) docs/architecture/build_pdf.py

clean:
	rm -rf data/sources data/landing data/quarantine warehouse models/*.pkl transform/target
