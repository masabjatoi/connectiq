# ConnectIQ

Upload a connections CSV (for example your LinkedIn export), process it, and see who is in your network:
founders, HR and recruitment people, engineers and more, with name, profile URL, position, company and
connection date. Filter, search, sort, page through and export the results as CSV.

One workflow: **Upload CSV → Validate → Process → Filter → Display results.**
No AI, no chat, no scraping. The complete plan and design are in [PLAN.md](PLAN.md).

## Run it

Requirements: Docker Desktop (or Docker Engine with the Compose plugin). Nothing else: PostgreSQL, Redis,
Python and Node all run in containers.

```bash
docker compose up --build
```

Then open **http://localhost:8080**, create an account, and upload your CSV.

On Windows you can instead run `scripts\docker-check.cmd` (double-click works). It builds and starts everything
in the background, checks service health and the web page, and writes the results and logs to
`docker-check.log` (git-ignored) in the project root.

The first start builds the images and takes a few minutes. Startup order is automatic:
`db` and `redis` become healthy → `migrate` applies the database migrations and exits → `api` and `worker`
start → `web` starts once the API answers its readiness check.

Stop with `Ctrl+C`, or `docker compose down` from another terminal. Your data stays in the `pgdata`
Docker volume. To delete everything, including all uploaded data:

```bash
docker compose down -v
```

### Getting your LinkedIn connections file

LinkedIn: **Settings → Data privacy → Get a copy of your data → Connections**. LinkedIn emails you a ZIP; the
file you upload is `Connections.csv` inside it. The note lines LinkedIn puts above the header are handled.

## Using it

1. **Upload** a `.csv` (up to 20 MB). You immediately see the rows and columns found, or a plain explanation
   of what is wrong with the file (missing columns, not a CSV, too large, empty...).
2. **Choose filters** (categories, connection dates, company, email) and click **Process file**.
3. **Processing** runs in the background worker; the progress bar updates every second. If it fails, the
   message says why and **Retry** runs it again.
4. **Results**: the category counts (click one to filter), a search box, more filters, a sortable, paged
   table, the list of skipped rows with reasons, and **Export CSV** for exactly what is shown.

"Open a previous file" reopens earlier results. Uploading the same file again returns the existing results.

### What gets skipped or flagged

| Situation | What happens |
| --- | --- |
| A row with no name and no profile URL | Skipped (LinkedIn exports contain such rows) |
| The same profile URL twice | The first row is kept; later ones are listed as duplicates |
| Two different people with the same name | Both kept: names are never used to merge |
| An invalid URL, date or email | That field is left empty and the row is kept, with a warning |

## Configuration

Everything has a working default; copy `.env.example` to `.env` to change values.

| Variable | Default | Meaning |
| --- | --- | --- |
| `POSTGRES_PASSWORD` | `connectiq` | Database password (change it for anything beyond local use) |
| `WEB_BIND` / `WEB_PORT` | `127.0.0.1` / `8080` | Where the app is served. `127.0.0.1` keeps it on this computer |
| `MAX_UPLOAD_MB` | `20` | Largest accepted file |
| `MAX_ROWS` | `100000` | Most data rows per file |
| `CSV_REQUIRED_COLUMNS` | `first_name,last_name,profile_url` | Columns a file must have (see the schema in PLAN.md) |
| `ALLOW_REGISTRATION` | `true` | Set `false` after creating your account to stop new sign-ups |
| `COOKIE_SECURE` | `false` | Set `true` when serving over HTTPS |
| `SESSION_TTL_HOURS` | `12` | How long a sign-in lasts |

## Tests

With Docker (runs the backend suite against the Compose PostgreSQL and Redis):

```bash
docker compose --profile test run --rm tests
```

Without Docker, for development (needs PostgreSQL 16 and Redis running locally):

```bash
cd backend
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
export DATABASE_URL=postgresql+psycopg://connectiq:connectiq@localhost:5432/connectiq
pytest                     # creates and uses a separate connectiq_test database
ruff check . && mypy       # lint and strict type check

cd ../frontend
npm ci
npm test && npm run build  # unit tests, strict TypeScript build
```

## Development without Docker

```bash
# backend (terminal 1, 2)
cd backend && alembic upgrade head
uvicorn app.main:app --reload --port 8000
celery -A app.worker worker -l info

# frontend (terminal 3): http://localhost:5173, /api is forwarded to port 8000
cd frontend && npm run dev
```

## Project layout

```text
backend/    FastAPI app, Celery worker, Alembic migrations, tests
  app/modules/auth         accounts and cookie sessions
  app/modules/uploads      file validation (reader.py) and the CSV schema (schema.py)
  app/modules/jobs         processing jobs: pipeline, Celery task, API
  app/modules/connections  cleaning, classification rules, filters, results, export
frontend/   React + TypeScript + Ant Design, served by nginx (which also proxies /api)
data/       your own exports (git-ignored, never committed)
PLAN.md     the single, current project plan
```

## Privacy

- Your CSV is stored only until processing completes, then deleted; the processed rows stay in your
  local database until you delete the upload (or the whole volume).
- Each account sees only its own uploads and results.
- Logs never contain names, emails or file contents.
- Keep real exports in `data/` (git-ignored). Never commit them.

## Verification status

Verified in the build environment: 147 backend tests (unit and integration, real PostgreSQL and Redis), lint and
strict type checks; frontend unit tests and strict build; the real LinkedIn export processed end to end in a
browser through the API, a Celery worker, Redis, PostgreSQL and this repository's nginx configuration.

Not verified there: building and running the Docker images themselves, because that environment could not pull
base images. `docker compose config` validates the Compose file. **The first `docker compose up --build` on your
machine is the remaining check**; if anything fails, the container logs (`docker compose logs api worker`) say why.
