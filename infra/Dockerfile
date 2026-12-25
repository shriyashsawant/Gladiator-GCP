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
COPY --from=web /web/out ./static
COPY dataset/sops ./sops
COPY dataset/policies ./policies
COPY dataset/history.jsonl dataset/synthetic_world_fixtures.jsonl ./
ENV RECORDS_PATH=synthetic_world_fixtures.jsonl
RUN useradd --no-create-home app
USER app
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
