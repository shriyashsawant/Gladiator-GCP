# Email Dispute Management

Turns a customer's complaint email into a case, hides private numbers, finds the company rule that
applies and lets a person decide. It never sends an email or moves money. All data is made up.

## Run it

Requires Python 3.12+, Node.js, and [uv](https://docs.astral.sh/uv/).

### macOS / Linux

```sh
brew install uv                 # once
make setup                      # once: Python and web packages
cp .env.example .env            # then fill in the passwords and secret
cd web && npm run build && cd ..
./demo/demo.sh start            # http://127.0.0.1:8000
```

For backend auto-reload while developing (API only): `make run`.
`make check` runs the lint, type and test checks.

### Windows (PowerShell)

```powershell
# Once: install uv (restart terminal afterwards)
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"

# Once: install Python and web packages
cd backend
uv sync --locked --extra dev
cd ..\web
npm install
cd ..

# Create .env and fill in the passwords and secret
Copy-Item .env.example .env

# Build the web screens
cd web
npm run build
cd ..

# Run the app on http://127.0.0.1:8000
cd backend
$env:STATIC_DIR="..\web\out"
$env:SQLITE_PATH="$env:TEMP\edm-demo.db"
$env:FILES_DIR="$env:TEMP\edm-demo-files"
$env:DATA_DIR="..\dataset"
$env:RECORDS_PATH="..\dataset\records\orders.jsonl"
uv run --env-file ..\.env uvicorn app.main:app --port 8000
```

*(You can also run `./demo/demo.sh start` from Git Bash or WSL if you have them installed.)*

For backend auto-reload while developing (API only):
```powershell
cd backend
$env:SQLITE_PATH="$env:TEMP\edm.db"
$env:FILES_DIR="$env:TEMP\edm-files"
uv run --env-file ..\.env uvicorn app.main:app --reload
```

To run the lint, type and test checks:
```powershell
cd backend
.venv\Scripts\ruff check . ..\tests
.venv\Scripts\mypy app
.venv\Scripts\pytest -q
```

### Adding a package

```sh
# Backend (from backend/) — works on macOS, Linux and Windows
uv add <package>                # runtime dependency
uv add --optional dev <package> # dev dependency

# Web (from web/)
npm install <package>
```

See [demo/](demo/README.md) for sample emails.

## Folders

| Folder | Holds |
|---|---|
| `backend/app/` | The application: `core/`, `errors/` and one folder for each job in `modules/` |
| `web/` | The screens (Next.js) |
| `dataset/` | [Made-up data](dataset/README.md): SOPs, policies, rules, sample emails |
| `tests/` | Automatic checks |
| `demo/` | Scripts and emails for showing the project |
| `docs/` | Documents, listed below |
| `infra/` | The Dockerfile |

## Documents

| Read | For |
|---|---|
| [docs/CODE_GUIDE.md](docs/CODE_GUIDE.md) | Every file in plain words |
| [docs/architecture.html](docs/architecture.html) | Clickable diagrams and the three roles (open in a browser) |
| [docs/PLAN.md](docs/PLAN.md) | The plan |
| [docs/TEAM_GUIDE.md](docs/TEAM_GUIDE.md) | Who builds what |
| [docs/DATA_FLOW.md](docs/DATA_FLOW.md) | What each step reads and writes |
| [docs/FINOPS.md](docs/FINOPS.md) | Costs: model calls, tokens, database, storage and hosting |
| [docs/backlog.csv](docs/backlog.csv) | The stories ([board](https://github.com/users/shriyashsawant/projects/1)) |
| [docs/requirements.docx](docs/requirements.docx) | The case study we were given |

A step that is not built yet answers 501 and names its story.
