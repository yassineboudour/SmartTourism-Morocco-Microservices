FROM python:3.13-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/home/smarttourism/.cache/huggingface \
    PYTHONPATH=/app

WORKDIR /app

# Only ai-rag-service installs PyTorch (CPU-only) and sentence-transformers.
COPY services/ai-rag-service/requirements.txt ./requirements.txt
RUN pip install --index-url https://download.pytorch.org/whl/cpu "torch>=2.5,<3" \
    && pip install -r requirements.txt

COPY ml/pyproject.toml ./ml/pyproject.toml
COPY ml/src ./ml/src
RUN pip install --no-deps -e ./ml

COPY shared ./shared
COPY services/ai-rag-service/rag_app ./rag_app
COPY ml/data/processed/places_ml.csv ./ml/data/processed/places_ml.csv
COPY rag/src ./rag/src
COPY rag/data/reviewed_context.json ./rag/data/reviewed_context.json
COPY rag/data/processed/national_tourism_corpus_documentary.json ./rag/data/processed/national_tourism_corpus_documentary.json
COPY rag/data/processed/national_osm_tags.json ./rag/data/processed/national_osm_tags.json
COPY rag/data/processed/trusted_landmarks_corpus.json ./rag/data/processed/trusted_landmarks_corpus.json
COPY data/processed/morocco_commune_assignments.csv ./data/processed/morocco_commune_assignments.csv

RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin smarttourism \
    && mkdir -p /home/smarttourism/.cache/huggingface \
    && chown -R smarttourism:smarttourism /home/smarttourism

USER smarttourism

EXPOSE 8004

HEALTHCHECK --interval=15s --timeout=5s --start-period=25s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8004/live', timeout=3)" || exit 1

CMD ["python", "-m", "uvicorn", "rag_app.main:app", "--host", "0.0.0.0", "--port", "8004", "--workers", "1", "--no-access-log"]
