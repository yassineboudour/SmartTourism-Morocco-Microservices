FROM python:3.13-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app

WORKDIR /app

COPY services/planner-ml-service/requirements.txt ./requirements.txt
RUN pip install -r requirements.txt

COPY ml/pyproject.toml ./ml/pyproject.toml
COPY ml/src ./ml/src
RUN pip install --no-deps -e ./ml

COPY shared ./shared
COPY services/planner-ml-service/planner_app ./planner_app
COPY ml/data/processed/places_ml.csv ./ml/data/processed/places_ml.csv
COPY rag/data/processed/national_tourism_corpus_documentary.json ./rag/data/processed/national_tourism_corpus_documentary.json
COPY rag/data/processed/national_osm_tags.json ./rag/data/processed/national_osm_tags.json
COPY data/processed/morocco_commune_assignments.csv ./data/processed/morocco_commune_assignments.csv

RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin smarttourism
USER smarttourism

EXPOSE 8003

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8003/live', timeout=3)" || exit 1

CMD ["python", "-m", "uvicorn", "planner_app.main:app", "--host", "0.0.0.0", "--port", "8003", "--workers", "1", "--no-access-log"]
