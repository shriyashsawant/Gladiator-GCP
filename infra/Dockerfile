FROM node:22-alpine AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
# uv installs exactly the versions in uv.lock.
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /bin/uv
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-install-project --no-cache
ENV PATH=/app/.venv/bin:$PATH
COPY backend/app ./app
COPY --from=web /web/out ./static
COPY dataset/rag ./data/rag
COPY dataset/rules ./data/rules
COPY dataset/records ./data/records
ENV DATA_DIR=data RECORDS_PATH=data/records/orders.jsonl
# The app may not write beside its code, so the databases it builds go to /tmp.
ENV SQLITE_PATH=/tmp/edm.db CHROMA_PATH=/tmp/chroma
# Bake in the free embedding model: the app user has no home folder to download it into.
ENV HOME=/app/home
RUN python -c "from app.core.models import LocalEmbeddings; LocalEmbeddings().embed_query('x')"
RUN useradd --no-create-home app && chown -R app /app/home
USER app
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080} --no-access-log"]
