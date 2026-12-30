# Email Dispute Management

Turns a customer's complaint email into a case, hides private numbers, finds the company rule that
applies and lets a person decide. It never sends an email or moves money. All data is made up.

## Run it

```
make setup                      # once: Python and web packages (needs uv: brew install uv)
cp .env.example .env            # then fill in the passwords and secret
cd web && npm run build && cd ..
./demo/demo.sh start            # http://127.0.0.1:8000
```
`make check` runs the lint, type and test checks. See [demo/](demo/README.md) for sample emails.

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
