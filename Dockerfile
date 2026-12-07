# One container for the cloud (Railway, Render, any Docker host): the built web app and the API together.
# Local development keeps using docker-compose.yml.

# ---- 1. build the web app
FROM node:20-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci --no-audit --no-fund || npm install --no-audit --no-fund
COPY frontend/ ./
RUN npx vite build

# ---- 2. the API, serving the built app as well
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    ENVIRONMENT=production \
    STATIC_DIR=/app/static \
    FILES_DIR=/app/data/bot_files
WORKDIR /app
COPY backend/requirements.txt ./
RUN pip install -r requirements.txt
COPY backend/ ./
COPY --from=web /web/dist /app/static
RUN useradd --create-home --uid 10001 cora && mkdir -p /app/data && chown -R cora /app/data
USER cora
EXPOSE 8000
# migrations, seed (permissions, roles, superadmin from env), then the server on the port the platform gives
CMD ["sh", "-c", "alembic upgrade head && python -m app.cli bootstrap && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
