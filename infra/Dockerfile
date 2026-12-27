FROM node:22-alpine AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY backend/pyproject.toml ./
COPY backend/app ./app
RUN pip install --no-cache-dir .
# Unstructured needs this language model; fetch it now, not while running.
RUN pip install --no-cache-dir https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl
COPY --from=web /web/out ./static
COPY dataset/sops ./sops
COPY dataset/policies ./policies
COPY dataset/history.jsonl dataset/synthetic_world_fixtures.jsonl ./
ENV RECORDS_PATH=synthetic_world_fixtures.jsonl
# Bake in the free embedding model: the app user has no home folder to download it into.
ENV HOME=/app/home
RUN python -c "from app.core.models import LocalEmbeddings; LocalEmbeddings().embed_query('x')"
RUN useradd --no-create-home app && chown -R app /app/home
USER app
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
