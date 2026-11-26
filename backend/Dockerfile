FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
RUN useradd -m -u 10001 app
COPY backend/requirements.txt backend/requirements-prod.txt ./
RUN pip install -r requirements-prod.txt
COPY backend/ ./backend/
COPY scripts/ ./scripts/
RUN mkdir -p /app/data && chown -R app /app
USER app
ENV DATA_DIR=/app/data ENV=prod EMBEDDED_WORKER=false
WORKDIR /app/backend
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --retries=5 CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/api/ready',timeout=2)"
# API: N gunicorn workers x M replicas.  Worker image: override CMD with `python -m coprof.worker`.
CMD ["gunicorn", "coprof.main:app", "-k", "uvicorn.workers.UvicornWorker", "-w", "3", "-b", "0.0.0.0:8000", "--timeout", "120", "--graceful-timeout", "30", "--access-logfile", "-"]
