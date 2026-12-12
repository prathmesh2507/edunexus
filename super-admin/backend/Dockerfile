FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend

WORKDIR /app
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt \
    && addgroup --system platform && adduser --system --ingroup platform platform \
    && mkdir -p /data/artifacts /app/backend/migrations \
    && chown -R platform:platform /data /app

COPY backend/ /app/backend/
COPY frontend/ /app/frontend/
USER platform
WORKDIR /app/backend
EXPOSE 5100
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5100/health/live', timeout=3)"
CMD ["gunicorn", "--bind", "0.0.0.0:5100", "--workers", "2", "--timeout", "60", "--graceful-timeout", "20", "app:app"]
