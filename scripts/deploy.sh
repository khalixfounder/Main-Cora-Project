#!/usr/bin/env bash
# Server-side deploy. Runs on the VPS only, as the `deploy` user, via the forced
# command in ~/.ssh/authorized_keys. The GitHub Actions key cannot run anything else.
#
# Expects the repository cloned at $APP_DIR with a read-only deploy key (or HTTPS clone).
# The production .env lives on the server and is never committed.
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/cora}"
DEPLOY_BRANCH="${DEPLOY_BRANCH:-main}"

COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"

cd "$APP_DIR"

if [ ! -f .env ]; then
  echo "==> Missing $APP_DIR/.env (production secrets are created on the server)" >&2
  exit 1
fi

echo "==> Fetching origin/${DEPLOY_BRANCH}"
git fetch --prune origin "$DEPLOY_BRANCH"
git reset --hard "origin/${DEPLOY_BRANCH}"

echo "==> Building and starting containers (${COMPOSE_FILE})"
docker compose -f "$COMPOSE_FILE" up -d --build --remove-orphans

echo "==> Waiting for health check"
# The API has no host port; check it from inside the app container.
for attempt in $(seq 1 30); do
  if docker compose -f "$COMPOSE_FILE" exec -T app python -c \
      "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)" \
      >/dev/null 2>&1; then
    echo "==> Deploy OK at $(git rev-parse --short HEAD)"
    exit 0
  fi
  sleep 2
done

echo "==> Health check failed after deploy" >&2
docker compose -f "$COMPOSE_FILE" ps >&2
exit 1
