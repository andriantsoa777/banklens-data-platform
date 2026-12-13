FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DBT_SEND_ANONYMOUS_USAGE_STATS=false
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY banklens banklens
COPY api api
COPY transform transform
COPY data/reference data/reference
COPY site site
# pipeline au build : l'image embarque un entrepôt et des modèles prêts à servir
ARG CUSTOMERS=2000
RUN BANKLENS_CUSTOMERS=${CUSTOMERS} python -m banklens run --resimulate && rm -rf data/sources data/landing
EXPOSE 8000
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
