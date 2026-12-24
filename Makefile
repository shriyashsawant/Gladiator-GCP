PY ?= python3

setup:
	cd backend && $(PY) -m venv .venv && .venv/bin/pip install -e ".[dev]"
	cd web && npm install
run:
	cd backend && APP_ENV=local AUTH_MODE=dev .venv/bin/uvicorn app.main:app --reload
check:
	cd backend && .venv/bin/ruff check . ../tests && .venv/bin/mypy app && .venv/bin/pytest -q
