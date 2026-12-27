PY ?= python3

setup:
	cd backend && $(PY) -m venv .venv && .venv/bin/pip install -e ".[dev]"
	cd backend && .venv/bin/pip install https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl
	cd web && npm install
run:
	set -a && . ./.env && set +a && cd backend && .venv/bin/uvicorn app.main:app --reload
db:
	cd backend && .venv/bin/python -m app.modules.records.repository
check:
	cd backend && .venv/bin/ruff check . ../tests && .venv/bin/mypy app && .venv/bin/pytest -q
