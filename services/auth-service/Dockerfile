FROM python:3.13-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app

WORKDIR /app

COPY services/auth-service/requirements.txt ./requirements.txt
RUN pip install -r requirements.txt

COPY shared ./shared
COPY services/auth-service/auth_app ./auth_app

RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin smarttourism
USER smarttourism

EXPOSE 8001

HEALTHCHECK --interval=15s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8001/live', timeout=3)" || exit 1

CMD ["python", "-m", "uvicorn", "auth_app.main:app", "--host", "0.0.0.0", "--port", "8001", "--workers", "1", "--no-access-log"]
