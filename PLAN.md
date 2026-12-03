# ConnectIQ: Implementation Plan

This is the only project plan. Anything else that describes ConnectIQ (the earlier
ARCHITECTURE.md / ARCHITECTURE.pdf, the Notion task plan, the online review doc) is superseded by this file.

Status: **v1 implemented, 3 December 2026** (section 12 says exactly what is verified and what is not).

## 1. Purpose

One workflow, nothing else:

**Upload CSV → Validate → Process → Filter → Display results (and export them).**

A signed-in user uploads a LinkedIn connections export, picks filters, starts processing,
watches the status, and reads the classified connections in a searchable, sortable, paginated
table: name, profile URL, position (designation), company, connected-on date, email when present,
and the categories each person falls into (Founder, HR & Recruitment, C-level, ...).
The filtered table can be downloaded as CSV.

## 2. Out of scope (removed or never built)

- Natural-language search, LLM chat, AI agents, prompt-based querying: **not part of ConnectIQ**.
  The repository never contained NL/LLM code; earlier planning documents that discussed it were removed.
- Dashboards, charts, enrichment providers, scraping, cloud sync, multiple workflows.
- ZIP uploads (CSV only), editing contacts, re-import diffing. Possible later, not planned now.

## 3. Evidence for the CSV schema

From the user's real LinkedIn export (`data/Connections.csv`, never committed), checked on 2 Dec 2026:

- Three note lines ("Notes:", an explanation, a blank line) **before** the header row.
- Header: `First Name, Last Name, URL, Email Address, Company, Position, Connected On`.
- 6,112 data rows; 184 rows carry only a date (no name, no URL); 5,928 real contacts.
- Dates are `dd Mon yyyy` (e.g. `02 Dec 2026`). URLs are `https://www.linkedin.com/in/<slug>`; 45 slugs are percent-encoded; 0 duplicate URLs.
- 196 full names are shared by different people (different URLs); 8 pairs even share a connection date.
  Names are therefore **never** used to merge records.
- Email is present for about 3% of rows.

The schema lives in `backend/app/modules/uploads/schema.py`: canonical fields with header aliases.
Required columns are configurable with `CSV_REQUIRED_COLUMNS` (default `first_name,last_name,profile_url`).

| Field | Accepted headers (case- and space-insensitive) |
| --- | --- |
| first_name | First Name, FirstName, Given Name |
| last_name | Last Name, LastName, Surname, Family Name |
| profile_url | URL, Profile URL, LinkedIn URL, LinkedIn Profile |
| email | Email Address, Email, E-mail |
| company | Company, Organization, Organisation, Employer |
| position | Position, Job Title, Title, Designation |
| connected_on | Connected On, Connected Date, Connection Date |

Unknown columns are reported back to the user and ignored.

## 4. Architecture

```text
Browser ──> web (nginx: static React app, proxies /api) ──> api (FastAPI)
                                                              │  enqueue after commit
                                                              ▼
                                         redis (broker) ──> worker (Celery)
                                                              │
                           api + worker ──> db (PostgreSQL 16)
```

| Service | Role |
| --- | --- |
| `web` | nginx serving the built React app on port 8080; proxies `/api/` to the API. The only port published to the host. |
| `api` | FastAPI. Auth, upload validation, job creation, results queries, CSV export. Never parses a whole file inside a request. |
| `worker` | Celery worker. Runs the processing pipeline for one job at a time per task. |
| `migrate` | One-shot container: `alembic upgrade head`, then exits. `api` and `worker` start only after it succeeds. |
| `db` | PostgreSQL 16 with a named volume. |
| `redis` | Celery broker and login rate-limit counters. |

### Engineering practices taken from the Jared backend (reviewed in `D:\Jared\backend`, `infra`, `frontend`)

Reviewed: `CLAUDE.md`, `app/main.py`, `app/worker.py`, `app/config.py`, `core/{errors,logging,pagination,body_limit,request_context,tasks,locks}.py`,
`db/{base,session,tenancy}.py`, `modules/intake/{models,pipeline,tasks}.py`, `modules/files/{reader,originals}.py`,
`modules/auth/deps.py`, `api/v1/health.py`, `tests/conftest.py`, `infra/local/docker-compose.yml`, frontend `CLAUDE.md`, `Dockerfile`, `nginx.conf`, `package.json`.
Not reviewed in depth: Jared's 30+ business modules (Filevine, mapping, matching, chatter, messaging), which have no counterpart here.

| Practice | In ConnectIQ |
| --- | --- |
| Modules with `models / schemas / repository / service / router` (+ pure `rules`), thin routers, services without FastAPI imports | `app/modules/{auth,uploads,jobs,connections}` |
| Error envelope `{"error": {code, message, details, request_id}}`; messages never contain user data | `app/core/errors.py` |
| structlog JSON logs with a scrubber; query strings redacted from access logs | `app/core/logging.py` |
| Request id on every response and log line | `app/core/request_context.py` |
| Unit of work: the request transaction commits **before** the response is sent; tasks use `unit_of_work()` | `app/db/session.py` |
| Enqueue Celery tasks only after commit | `app/core/tasks.py` |
| Idempotent tasks, `acks_late`, `reject_on_worker_lost`, bounded retries with backoff for transient errors | `app/worker.py`, `app/modules/jobs/tasks.py` |
| Owner-scoped repositories: other users' records answer 404, never 403 | `app/db/ownership.py` |
| Body-size limit before the route reads the body | `app/core/body_limit.py` |
| Pagination with an allow-list of sort keys and a primary-key tie-breaker | `app/core/pagination.py` |
| `/healthz` (process up) and `/readyz` (database and Redis reachable) | `app/api/health.py` |
| UUIDv7 primary keys, naming conventions, timestamp mixins | `app/db/base.py` |
| Tests against a real PostgreSQL test database built with Alembic; task sender swapped in tests | `backend/tests/conftest.py` |
| Compose: health checks, one-shot migration service, services wait on `service_healthy` / `service_completed_successfully` | `docker-compose.yml` |

Deliberately **not** copied: S3/MinIO original-file storage (ConnectIQ keeps the upload in Postgres until processing
finishes, then deletes it), staff/partner roles, SSO, refresh-token rotation, Celery beat, Sentry, audit tables.

## 5. Data model (PostgreSQL)

| Table | Key columns | Notes |
| --- | --- | --- |
| `users` | id, email (unique, lower-cased), password_hash | argon2id hashes |
| `user_sessions` | id, user_id, token_hash (unique), expires_at, revoked_at | Only a SHA-256 of the session token is stored |
| `uploads` | id, owner_id, original_filename, size_bytes, sha256, encoding, delimiter, header_row, columns, column_map, unknown_columns, data_rows | Unique `(owner_id, sha256)`: the same file uploaded twice returns the existing upload |
| `upload_contents` | upload_id (PK), content (bytea) | The temporary copy of the file. Deleted when processing completes, or with the upload |
| `processing_jobs` | id, owner_id, upload_id (unique), status, filters, attempts, total/processed/valid/invalid/duplicate rows, summary, rules_version, error_code, error_message, queued/started/finished_at | One job per upload: a second "process" request returns the same job |
| `connections` | id, job_id, owner_id, row_number, first/last/full name, profile_url, profile_key, email, company, position, connected_on, categories (text[]), auto_categories (text[]), categories_overridden, seniority | Unique `(job_id, profile_key)`; GIN index on categories; trigram index for search; index `(owner_id, profile_key)` for category fixes |
| `category_overrides` | id, owner_id, profile_key, categories (text[]) | A user's category fix for one person; unique `(owner_id, profile_key)` |
| `row_issues` | id, job_id, owner_id, row_number, code, field, severity, duplicate_of_row | Codes only, never cell values |

Every owned table carries `owner_id` and every query filters on it in SQL.

## 6. Processing lifecycle

```text
upload (validated) ──process──> queued ──worker──> processing ──> completed
                                   ▲                   │
                                   └──── retry ─────── failed
```

1. **Upload** (`POST /api/v1/uploads`, synchronous, fast): extension `.csv`, size limit (`MAX_UPLOAD_MB`, default 20),
   not empty, no NUL bytes, decodes as UTF-8 (BOM allowed) or Windows-1252, delimiter sniffed (`,` `;` tab),
   header row found within the first 20 rows, required columns present, at most `MAX_ROWS` (100,000) and
   `MAX_COLUMNS` (60). A failure answers 422 with a code and a plain message. The bytes are stored in `upload_contents`.
2. **Process** (`POST /api/v1/uploads/{id}/process`): creates the job as `queued` with the chosen filters and
   enqueues `jobs.process` after commit. Repeating the request returns the existing job (200), never a second one.
3. **Worker**: claims the job with `SELECT … FOR UPDATE SKIP LOCKED` only if it is `queued` (or `processing` but stale
   after `JOB_STALE_SECONDS`, which covers a crashed worker). Sets `processing`, then reads every row:
   trims and normalizes text, normalizes the profile URL to `in/<slug>`, parses the date, checks the email, classifies the
   position, and detects duplicates by profile URL (first one kept, later ones recorded as `row.duplicate`).
   Progress (`processed_rows`) is saved every 500 rows in its own short transaction.
4. **Finish**: in **one** transaction, delete any earlier rows of this job, insert connections and row issues, write the
   counts and category summary, mark `completed`, and delete the temporary file content.
5. **Failure**: a problem with the file itself marks the job `failed` with a safe message, without retrying. A database or broker
   outage is retried by Celery with exponential backoff (max 3), with the job put back to `queued` first. Anything else
   marks the job `failed` (`processing.error`). The file content is kept so `POST /api/v1/jobs/{id}/retry` can run it again.

Invalid rows: a row with neither a name nor a profile URL is skipped (`row.no_identity`); a row with more cells than
headers is still read (extra cells ignored) and noted (`row.extra_cells`). Problems in one field (bad URL, date or email)
keep the row, blank that field and record a warning.

## 7. Classification (deterministic, no LLM)

Rules in `backend/app/modules/connections/rules.py`, versioned (`RULES_VERSION`). The position is lower-cased,
accents removed, abbreviations expanded (`sr`, `mgr`, `hr`, `ta`, `bd`), split into segments on `|`, `·`, `,` and ` @ `/` at `,
and matched on whole words. Segments starting with `ex-` or `former` are ignored; `aspiring`, `student`, `intern`
mark Student / Early career.

Categories (a contact can have several): Founder, C-level, HR & Recruitment, Technology & Engineering, Sales & Business
Development, Marketing, Finance, Operations, Product & Design, Consulting, Education & Research, Student / Early career,
Other (position present, no rule matched), Unknown (no position). Example: "CTO" is C-level and Technology, never Founder;
"Account Executive" is Sales, never C-level; "Owner" counts as Founder only at the start of a role ("Owner & CEO"), so
"Process Owner" does not. Text after " at " or "@" is a company name and is never classified.

On the real export (rules version 2026-12-03.2): 5,928 connections; Founder 324, C-level & Board 297, HR & Recruitment 1,137,
Technology 2,633, Other 733, Unknown 151. A labelled sample of real titles (precision per category) is the next quality step.

**Seniority** (rules version 2026-12-03.3, same file): one level per connection, from the same title. Founder or C-level
means VP / C-level / Founder; otherwise the highest of: VP, managing/general partner, board member (executive); director,
head, general/country manager (Head / Director); senior, lead, principal, manager, supervisor, assistant/associate director
or VP (Senior / Lead / Manager); junior, intern, trainee, student, graduate (Entry / Junior / Student). A title with none of
these is "Mid-level or unclear", which is honest: "Software Engineer" says nothing about rank. "Assistant Manager",
"Lead Generation" and "Headhunter" are excluded from the levels their words suggest. Checked by reading the most common
titles at each level in the real export.

## 8. API (`/api/v1`)

| Method and path | Purpose |
| --- | --- |
| `POST /auth/register`, `POST /auth/login`, `POST /auth/logout`, `GET /auth/me` | Cookie session (HttpOnly, SameSite=Strict) |
| `POST /uploads` | Upload and validate a CSV (201, or 200 if this user already uploaded the same bytes) |
| `GET /uploads` | The user's uploads, newest first, paginated |
| `GET /uploads/{id}`, `DELETE /uploads/{id}` | One upload; delete removes its job, results and stored content |
| `POST /uploads/{id}/process` | Start processing with filters (202, or 200 with the existing job) |
| `GET /jobs/{id}` | Status, progress, counts, category summary, safe error |
| `POST /jobs/{id}/retry` | Retry a failed job (409 otherwise) |
| `GET /jobs/{id}/connections` | Results with filters, search, sort, pagination |
| `GET /jobs/{id}/issues` | Skipped and flagged rows (row number, code, field) |
| `GET /jobs/{id}/export.csv` | The filtered results as CSV, formula-safe |
| `GET /meta/categories`, `GET /meta/seniority` | Category and seniority keys and labels for the filter controls |
| `PUT`/`DELETE /jobs/{id}/connections/{cid}/categories` | Fix one person's categories / undo the fix (applies in every job of the user) |
| `POST /jobs/{id}/categories/by-title` | Fix every connection in the job with exactly this title |
| `GET /jobs/{id}/unmatched-titles` | Most common titles the rules put in Other, with counts |
| `GET /jobs/{id}/changes`, `GET /jobs/{id}/changes/{added,removed}` | Compare with the previous upload (or `?against=<job>`) |
| `GET /jobs/{id}/companies` | Connections grouped by company, per-category and per-level counts |
| `GET /jobs/{id}/stats` | Connections per month and per seniority level, for the charts |
| `GET /healthz`, `GET /readyz` | Liveness and readiness (not under `/api`) |

Filters: `categories` (any of), `seniority` (any of), `q` (name, company or position contains), `company` (contains),
`company_is` (exactly, case-insensitive), `connected_from` / `connected_to`, `has_email`, `missing` (`company`, `position`).
Sort keys: `name`, `company`, `position`, `connected_on`, `row_number`; order `asc`/`desc`.

## 9. Frontend

React 18, TypeScript (strict), Vite, Ant Design 5, TanStack Query. One page after sign-in:

1. Upload (drag and drop): file name, size, rows found, columns found, unknown columns, or the validation error.
2. Filters: categories, connected date range, company, has email.
3. Process: a progress bar polls `GET /jobs/{id}` until `completed` or `failed`; a failed job shows its message and a Retry button.
4. Results, in tabs:
   - Connections: category counts (click to filter), search, filters (including seniority), sortable server-side paginated
     table with a seniority column, a fix button on each row's categories (fixed ones shown in blue), skipped-rows list,
     CSV export of the current filters.
   - Overview: bar charts of categories and seniority (click a bar to open those people) and a column chart of connections
     per month, with hover tooltips and a "Show as tables" switch. Plain SVG/HTML, no chart library.
   - Companies: grouped by company with category and level breakdowns; click a company to open its people.
   - Changes: new and no-longer-present people compared with an earlier upload.
   - Unrecognised titles: the most common "Other" titles, each fixable in one step.
A "Recent files" selector reopens earlier results. Sign-in / create-account screen.

## 10. Security and privacy

- Passwords hashed with argon2id; sessions are random 256-bit tokens in an HttpOnly, SameSite=Strict cookie; only their hash is stored.
- State-changing requests must carry `X-Requested-With: ConnectIQ` (CSRF defence on top of SameSite).
- Login is rate-limited per email and IP (Redis).
- Every owned query filters on `owner_id` in SQL; another user's upload, job or results answer 404.
- Uploads: size limit enforced by middleware before parsing, extension and content checks, no filesystem paths derived from
  file names (content lives in Postgres), file name stored only as display text (sanitized, max 255).
- Parameterized SQL only (SQLAlchemy). Sort columns come from an allow-list.
- Errors use the envelope with fixed messages; internal exceptions are never returned.
- Logs are JSON with a scrubber for names, emails and query strings; cell values are never logged.
- CSV export prefixes cells starting with `=`, `+`, `-`, `@`, tab or carriage return with `'` (formula injection).
- Security headers on the API and on nginx (CSP, nosniff, frame-deny, referrer policy).
- Only the web port is published; Postgres, Redis and the API are reachable only inside the Compose network.
- `data/` and `.env` are git-ignored; the real export never enters the repository.

## 11. Testing

| Layer | Tests (backend/tests) |
| --- | --- |
| Unit | CSV reading (preamble, BOM, encodings, delimiters, limits), header and schema validation, normalization, classification, seniority levels, filter parsing, export escaping |
| Integration (real PostgreSQL and Redis) | Auth API, upload API (validation errors, duplicate upload), processing lifecycle (queued → completed, failed, retry, stale reclaim, idempotent re-run), duplicate handling, results filters/sort/pagination, export, ownership isolation (404s), repositories, upload security (size limit, path-like names, CSRF header) |
| Integration, Phase 2 | Category fixes (counts, validation, follows the person into a newer file, undo everywhere, rows without URL, fix by title, privacy between users), unrecognised titles, changes between uploads (both directions, bad comparisons), companies (grouping, category filter, exact-company click), stats (month gaps filled), migration 0002 backfill and downgrade on a database with old results |
| Frontend | Vitest: query-string building, status helpers, chart scales, column shapes and month labels; TypeScript build |
| CI | GitHub Actions (`.github/workflows/ci.yml`): the backend and frontend checks above on every push, plus building every Docker image and starting the stack |
| End to end | Real stack (API + Celery worker + Redis + Postgres + built frontend), the real export processed through the API |

## 12. Phases and status

| Phase | Content | Status |
| --- | --- | --- |
| 1 Inspection | Repo, real CSV, Jared backend/infra/frontend | Done |
| 2 Cleanup and plan | Competing plans removed, real CSV moved to git-ignored `data/`, this plan | Done |
| 3 Backend | Models, migration, upload validation, pipeline, jobs, API, worker, auth, ownership | Done |
| 4 Frontend | Sign-in, upload, filters, status, results, issues, export | Done |
| 5 Docker | Dockerfiles, Compose (db, redis, migrate, api, worker, web, tests), health checks, README | Done, see below |
| 6 Verification | Tests, builds, end-to-end on the real export | Done, see below |
| 7 Phase 2 | Seniority, category fixes, unrecognised titles, changes, companies, charts, CI (section 13) | Done, see below |

Verified (3 December 2026):

- Backend: 147 tests passing against real PostgreSQL 16 and Redis 7 (unit, API, lifecycle, retries, ownership, security);
  `ruff` clean; `mypy --strict` clean.
- Frontend: Vitest passing; strict TypeScript production build.
- End to end in Chrome: sign-up, invalid file rejected with a clear message, the real export (6,112 rows) uploaded,
  processed by a real Celery worker over Redis, results filtered, searched, sorted, issues listed and CSV exported,
  served through this repository's `nginx.conf` (tested with `nginx -t` and live, CSP enforced).
- Compose file validated with `docker compose config`; the worker health-check command tested against a live worker.
- Bug found by the end-to-end run and fixed: the worker process did not load every model (regression test added).

Docker: the build environment could not pull base images, so the images were first built and started on the owner's
machine (reported running on 3 December 2026). From Phase 2 on, the CI `docker` job builds every image and starts the
stack on each push.

Phase 2 verified (3 December 2026):

- Backend: 203 tests passing (56 new), `ruff` and `mypy --strict` clean, on Python 3.13 and on 3.12 (the Docker and CI
  version) with the pinned requirements.
- Frontend: 15 Vitest tests; strict TypeScript production build.
- Migration 0002 applied to a database holding the real export processed by Phase 1 (11,856 rows): backfilled in 2.5 s.
- End to end in Chrome through nginx with an older and a newer export made from the real file: a category fix made on the
  older file appeared on the same person in the newer one (marked as edited); seniority filter and export column; Overview
  charts with tooltips; clicking a bar or a company opens exactly those people (94 of 94); Changes showed 424 new, 5 gone,
  5,499 in both, equal to an independent count from the two files; fixing the most common unrecognised title updated
  its 16 connections and the counts.
- `actionlint` clean on the workflow. Its first run on GitHub is the remaining check.

## 13. Phase 2: better answers from the same file

Scope agreed on 3 December 2026; built and verified the same day (section 12). Still no LLM, no scraping, no third-party enrichment: everything below works from the
columns already in the export. Ordered by build sequence.

| # | Feature | Design | Done when |
| --- | --- | --- | --- |
| 2.1 | Seniority | Rules in `rules.py` give each connection one level: Entry / Junior, Mid-level, Senior / Lead / Manager, Head / Director, VP / C-level / Founder, Unknown. Highest level across the current roles of the title wins; past roles (`ex-`, `former`) are ignored as for categories. Stored in `connections.seniority`; existing rows are backfilled by the migration. | Filter `seniority` (any of) on results and export; column in the table and the CSV; unit tests on real-style titles (`Assistant Manager` is Mid, `Executive Assistant to the CEO` is not VP/C-level) |
| 2.2 | Category fixes | A user can replace a connection's categories. The fix is saved per person (`category_overrides`, unique per owner and normalized profile URL), applied to that person in every job of the user, including files uploaded later. `auto_categories` keeps what the rules said so a fix can be undone. A "fix all with this title" action applies the same fix to every connection in the job with that exact title. Category counts are recalculated after every change. | `PUT`/`DELETE /jobs/{id}/connections/{cid}/categories`, `POST /jobs/{id}/categories/by-title`; a re-uploaded file shows the fix; counts match the table; another user's connection answers 404 |
| 2.3 | Unrecognised titles | `GET /jobs/{id}/unmatched-titles`: the most common titles the rules put in Other, with counts, so missing keywords are visible. | Titles grouped case-insensitively, most common first; each can be opened in the table or fixed in one step (2.2) |
| 2.4 | Compare with an earlier upload | Matches people by normalized profile URL (`profile_key`). Default comparison: the user's most recent completed upload made before this one; any other completed upload can be chosen. Rows without a profile URL can't be matched and are counted separately. | `GET /jobs/{id}/changes` (counts) and `/changes/added`, `/changes/removed` (paginated lists); correct on a test pair of files |
| 2.5 | Company view | Connections grouped by company (case-insensitive), with a count per category, searchable, sortable by size or name, and limited to the selected categories when any are chosen ("companies where I know HR people"). Clicking a company filters the results to exactly that company (`company_is`). | `GET /jobs/{id}/companies`; counts agree with the filtered table |
| 2.6 | Charts | Overview tab: bar chart of categories, bar chart of seniority, connections added per month (from Connected On). Plain SVG, no chart library, so no new dependency or CSP change. | `GET /jobs/{id}/stats`; month totals add up to the connections that have a date |
| 2.7 | Automatic tests on GitHub | GitHub Actions on every push and pull request: backend `ruff`, `mypy --strict` and `pytest` against PostgreSQL 16 and Redis 7 service containers; frontend type check, Vitest and production build; `docker compose build` of every image. | Workflow file in `.github/workflows/ci.yml`; the first run on GitHub is green |

Not in Phase 2: user-defined title rules (a fix by title applies to that file's people, not to future strangers with
the same title), notes or contact status per person, location or industry (not in the export).

## 14. Next candidates (not scheduled)

ZIP upload of the LinkedIn archive; user-defined title rules; notes and contact status per person.
