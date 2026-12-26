FROM node:22-bookworm-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/src ./src
COPY frontend/index.html frontend/tsconfig.json frontend/vite.config.ts ./
ENV VITE_API_URL=/
RUN npm run build

FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.11.2 /uv /usr/local/bin/uv
WORKDIR /srv/backend
ENV UV_PROJECT_ENVIRONMENT=/opt/venv PATH="/opt/venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-cache
COPY backend/app app
COPY backend/migrations migrations
COPY backend/alembic.ini .
COPY data/ /srv/data/
COPY --from=web /web/dist /srv/web
ENV APP_ENV=production WEB_DIST=/srv/web SIMULATOR_ENABLED=true PORT=10000
USER 10001:10001
RUN test -s /etc/ssl/certs/ca-certificates.crt && test -r /etc/ssl/certs/ca-certificates.crt \
    && for file in /srv/data/restaurants.json /srv/data/restaurants.csv /srv/data/dishes.json /srv/data/dishes.csv /srv/web/index.html; do test -s "$file" && test -r "$file" || exit 1; done
CMD ["python", "-m", "app.serve"]
