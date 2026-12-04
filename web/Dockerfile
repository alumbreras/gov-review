# gov-review web app for Cloud Run (or any container host).
# No credentials in the image: keys and DATABASE_URL arrive as environment variables (Secret Manager on Cloud Run).
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
# data/ holds the download cache (and the SQLite file when DATABASE_URL is not set): writable by the app user.
RUN mkdir -p data/cache && chown -R nobody:nogroup data
# Smoke test: if the app does not import, the build fails here and not on Cloud Run.
RUN DATABASE_URL= python -c "import app; assert any(r.path == '/api/status' for r in app.app.routes)" && rm -f data/gov.db
USER nobody
EXPOSE 8080
CMD exec uvicorn app:app --host 0.0.0.0 --port ${PORT:-8080} --proxy-headers --forwarded-allow-ips='*'
