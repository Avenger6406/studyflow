# syntax=docker/dockerfile:1.10
# One image: the API serves the built web app. Three stages keep build tools out of the runtime.

# ---- 1. web app -------------------------------------------------------------------------------
FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---- 2. Python dependencies -------------------------------------------------------------------
FROM python:3.13-slim AS deps
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /src
# Dependencies first (cached layer), then the project itself, from the lock file only.
COPY backend/pyproject.toml backend/uv.lock backend/README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/src ./src
RUN uv sync --frozen --no-dev --no-editable

# ---- 3. runtime -------------------------------------------------------------------------------
FROM python:3.13-slim AS runtime
LABEL org.opencontainers.image.title="StudyFlow" \
      org.opencontainers.image.description="Study planner that paces every course to its exams" \
      org.opencontainers.image.source="https://github.com/Avenger6406/studyflow" \
      org.opencontainers.image.licenses="MIT"
# Security fixes released since the base image was built, then an unprivileged user. pip goes too:
# nothing installs packages at runtime, and the libraries pip bundles only widen what an attacker could use.
RUN apt-get update && apt-get upgrade --yes --no-install-recommends && rm -rf /var/lib/apt/lists/* \
 && python -m pip uninstall --yes --quiet pip \
 && groupadd --system --gid 10001 studyflow \
 && useradd --system --uid 10001 --gid studyflow --no-create-home --shell /usr/sbin/nologin studyflow \
 && mkdir /data && chown studyflow:studyflow /data
WORKDIR /app
COPY --from=deps /app/.venv /app/.venv
COPY backend/alembic.ini ./
COPY backend/migrations ./migrations
COPY --from=web /web/dist ./static
COPY deploy/entrypoint.sh /usr/local/bin/entrypoint
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    STUDYFLOW_ENV=prod \
    STUDYFLOW_STATIC_DIR=/app/static \
    STUDYFLOW_DATABASE_URL=sqlite:////data/studyflow.db
USER 10001:10001
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2)"]
ENTRYPOINT ["entrypoint"]
CMD ["uvicorn", "--factory", "studyflow.main:create_app", "--host", "0.0.0.0", "--port", "8000"]
