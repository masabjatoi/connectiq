# ConnectIQ: Implementation Plan

This is the only project plan. Anything else that describes ConnectIQ (the earlier
ARCHITECTURE.md / ARCHITECTURE.pdf, the Notion task plan, the online review doc) is superseded by this file.

Status: **v1 implemented, 3 December 2026; Phase 5 (saved details per person) added 19 December 2026**
(section 12 says exactly what is verified and what is not).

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
- ZIP uploads (CSV only), editing the export's own columns (name, company, position). Possible later, not planned now.
  (Notes, status and other details per person are Phase 5, section 16; re-import diffing is the Changes tab.)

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
| `connections` | id, job_id, owner_id, row_number, first/last/full name, profile_url, profile_key, email, company, company_key, position, connected_on, categories (text[]), auto_categories (text[]), categories_overridden, seniority | Unique `(job_id, profile_key)`; GIN index on categories; trigram index for search; index `(owner_id, profile_key)` for category fixes |
| `category_overrides` | id, owner_id, profile_key, categories (text[]) | A user's category fix for one person; unique `(owner_id, profile_key)` |
| `classification_rules` | id, owner_id, kind, match, phrase, phrase_key, add_categories, remove_categories, level | The user's own rules; unique `(owner_id, kind, match, phrase_key)` |
| `custom_categories` | id, owner_id, key (`c_` + 10 hex), label, label_key | The user's own categories; unique key and name per user |
| `people` | id, owner_id, profile_key, country, location, status, score, tags (text[]), notes, next_follow_up, last_contacted_on | What the user saved about a person (Phase 5); unique `(owner_id, profile_key)`, not tied to any file |
| `contact_events` | id, owner_id, profile_key, occurred_on, channel, direction, summary | The person's contact history (Phase 5) |

`users.rules_revision` counts changes to a user's rules and categories; `processing_jobs.rules_version` records
`<built-in version>/<revision>` for the results; `connections.company_key` is the company name for grouping.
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

The built-in rules are the defaults, not the limit: each user extends them with their own rules and categories, which
apply to all their results, past and future (section 14). Precedence: a fix for one person > the user's rules > the
built-in rules. One engine (`connections/ruleset.py`) classifies during processing, when results are re-classified, and
in the rule preview.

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
| `GET /meta/categories`, `GET /meta/seniority` | Built-in category and seniority keys and labels |
| `GET/POST /categories`, `PATCH/DELETE /categories/{key}` | The user's categories: built-in, then their own (create, rename, delete) |
| `GET/POST /rules`, `PUT/DELETE /rules/{id}` | The user's own rules; every change re-classifies all their results |
| `POST /rules/preview` | What a title gets from the built-in rules, the user's rules and a draft rule; draft matches in a job |
| `GET /rules/builtin` | The built-in rules, read-only |
| `PUT`/`DELETE /jobs/{id}/connections/{cid}/categories` | Fix one person's categories / undo the fix (applies in every job of the user) |
| `GET /jobs/{id}/unmatched-titles` | Most common titles the rules put in Other, with counts |
| `GET /jobs/{id}/changes`, `GET /jobs/{id}/changes/{added,removed}` | Compare with the previous upload (or `?against=<job>`) |
| `GET /jobs/{id}/companies` | Connections grouped by company, per-category and per-level counts |
| `GET /jobs/{id}/stats` | Connections per month and per seniority level, for the charts |
| `GET/PUT/DELETE /jobs/{id}/connections/{cid}/person` | A person's saved details (PUT replaces them; DELETE forgets them and their history) |
| `POST /jobs/{id}/connections/{cid}/person/events`, `DELETE /people/events/{eid}` | Log or delete a contact |
| `GET /jobs/{id}/people/summary` | People per status, follow-ups due, saved people not in this file |
| `GET /people/options` | Statuses, channels, and the countries and tags the user has saved |
| `POST /people/import` | Add to saved details from a CSV with a Profile URL column (never clears anything) |
| `GET /healthz`, `GET /readyz` | Liveness and readiness (not under `/api`) |

Filters: `categories` (any of), `seniority` (any of), `q` (name, company or position contains), `company` (contains),
`company_is` (the same company: case, punctuation and legal suffix ignored), `connected_from` / `connected_to`, `has_email`, `missing` (`company`, `position`),
and on saved details (Phase 5): `status` (any of; `not_contacted` includes people with nothing saved), `country` (any of, case-insensitive),
`tags` (any of), `follow_up_due`, `has_notes`.
Sort keys: `name`, `company`, `position`, `connected_on`, `row_number`, `follow_up`, `last_contacted`, `score`; order `asc`/`desc`.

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
   - Rules: the user's rules (create, edit with a live "try a title" preview, delete), their own categories (add,
     rename, delete), the most common unrecognised titles (each turns into a rule in one step), and the built-in
     rules read-only. A banner shows while results are being re-classified.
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
| Integration, Phase 3 | Rules apply to earlier files, later files and people never seen before; exact, contains, remove and seniority rules; a person's fix beats rules; validation, duplicates and limits; own categories everywhere (filters, counts, companies, export, fixes), rename and delete clean-up; privacy between users; stale results re-classified when opened (queued once); re-classification idempotent and locked; preview; built-in rules listing; company spellings grouped; migration 0003 backfill and a downgrade that keeps built-in keys |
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
| 8 Phase 3 | Own rules and categories, automatic re-classification, preview, company names (section 14) | Done, see below |
| 9 Phase 4 | Chat over the results with read-only tools, Research on a person (section 15) | Done except a live Groq/Tavily call, see below |
| 10 Phase 5 | Saved details per person, contact history, details import, carried over to newer exports (section 16) | Done, see below |

Verified (19 December 2026, Phase 5): 308 backend tests against real PostgreSQL 16 and Redis 7 (19 new: saving, validation,
contact history, filters and sorting, export, summary, carry-over to a newer export, deleting an old upload, the import,
ownership, migration 0004 up and down); the importer also read the owner's own research files correctly (6,112 and 20 rows); `ruff` and `mypy --strict` clean; 19 frontend tests and the strict production build.
End to end in headless Chrome with synthetic files, through the API, a Celery worker, Redis and PostgreSQL: sign up, process a
file, save a person's status, score, country, tags and notes, log a contact (status moved to Contacted), import a details CSV
(one person not yet in any file), filter by follow-ups due and by status, then process a newer export: saved details and the
contact history showed for the people it still contains, the imported person appeared with his saved status, and the bar
reported the person no longer in the file. Not verified: Docker images and the real LinkedIn export with Phase 5 (run them
on the owner's machine).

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

Phase 3 verified (3 December 2026):

- Backend: 241 tests passing on Python 3.12 and 3.13; `ruff` and `mypy --strict` clean. Frontend: 15 tests; strict build.
- Re-classifying 11,427 real rows (3,034 distinct titles, two files) took 0.4 s; a second run changes nothing.
- End to end in Chrome with a real Celery worker, on files made from the real export: a rule made from the most common
  unrecognised title moved its 14 people from Other to Technology in every file (applied in about 2.5 s); an own
  category with a "contains" rule matched the 3 people the preview predicted; a remove rule took Consulting off the 5
  "software consultant" titles the preview predicted; a newer upload got all three rules with no action; deleting the
  category removed it everywhere; company spellings merged (3,939 groups to 3,907).
- Bugs found and fixed during verification, each now covered by a test: the 0003 downgrade's pattern for own category
  keys (`c_%`) also matched the built-in `c_level` (now an exact pattern); category dropdowns searched internal keys,
  so own categories couldn't be found by typing their name; random rule ids made list order arbitrary (now creation
  time); the rule preview could briefly show the previous rule's numbers (now only numbers for the current form).

Phase 4 verified (4 December 2026):

- Backend: 271 tests passing on Python 3.12 and 3.13 (30 new: the tool loop with a scripted model and fake search,
  and the HTTP clients with mocked responses); `ruff` and `mypy --strict` clean. Frontend: 18 tests; strict build.
- The real HTTP clients against a local stand-in server that speaks the OpenAI chat-completions and Tavily formats:
  `python -m app.modules.assist.check` reported the tool call, the final answer and the search as OK.
- End to end in Chrome through nginx with a real worker, on a file made from the real export, the API set to the
  stand-in: the Chat tab answered "how many founders" with 323 (equal to the Founder count in Connections), showed
  the lookup and 5 person cards; Research opened with the wrong-person warning, a summary and 2 numbered sources; a
  second question used `top_companies`; Clear conversation reset it. With the assistant off the tab shows how to
  turn it on and no question box.
- Of the 190 email addresses in the file, none appeared in any request sent to the model or the search.
- Bug found and fixed: the Chat tab crashed when an answer arrived, because an effect returned the value of
  `scrollIntoView`, which current Chrome makes a Promise, and React called it as a cleanup. Fixed, and a test now
  fails on any `useEffect` arrow that returns a value other than a state setter's.
- Fixes after first use with Groq and Tavily (4 December 2026), from the owner's report: the Research button only
  appeared when the model had called a lookup tool in that answer, and research summaries mixed in other people
  with the same name. Now cards follow the names in the answer, Research is also on every row of the Connections
  table, and research results are checked by name and company before the model sees them (section 15). 286 backend
  tests (15 new); in Chrome, with a stand-in search that returns a real match, a same-name person at another firm
  and an unrelated page for each query: the summary used only the match and the company page, the stranger was
  listed apart and never sent to the model; a follow-up answered without any lookup still showed a card with
  Research; Research from the table opened for a row.
- First live run with Groq and Tavily (4 December 2026, recording the tutorial on fictional data): person matching
  worked (a fictional founder got "no web results clearly about this person"), but the company paragraph merged two
  real, unrelated firms that share the fictional company's name, and Groq wrote markdown that showed as raw
  asterisks. Fixed: company pages must be linked to the confirmed person; markdown markers are stripped. 289 tests.
- Not verified: real calls to Groq and Tavily (unreachable from the build environment). Run
  `docker compose exec api python -m app.modules.assist.check` with real keys; the stand-in only proves ConnectIQ's
  side of the protocol, not answer quality.

## 13. Phase 2: better answers from the same file

Scope agreed on 3 December 2026; built and verified the same day (section 12). The "fix all with this title" action
of 2.2 was later replaced by rules (3.5). Still no LLM, no scraping, no third-party enrichment: everything below works from the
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

## 14. Phase 3: rules as data, nothing one-time

Requested on 3 December 2026: every correction must be reusable and generic, not tied to the current built-in rules or to
the people in one file. Built and verified the same day (section 12).

**Precedence, highest first:** a fix for one person (2.2) > the user's own rules > the built-in rules.

| # | Feature | Design | Done when |
| --- | --- | --- | --- |
| 3.1 | Own rules | A rule has a phrase and a match type: **title contains** (whole words, in any current role of the title, like the built-in rules) or **title is exactly** (whole title, ignoring case, spacing and punctuation). A category rule **adds** and/or **removes** categories ("Consultant" at an IT firm: add Technology, remove Consulting). A seniority rule sets a level; when several own rules match, the highest level wins. Rules are per user (`classification_rules`), validated (known categories, at least one effect, at most 500 rules). | `GET/POST/PUT/DELETE /api/v1/rules`; unit tests on titles unrelated to the owner's file |
| 3.2 | Own categories | Users add categories of their own ("Investors", "Alumni") with a label; key `c_<id>`. They work everywhere a built-in category works: rules, fixes, filters, counts, charts, companies, export. Renaming keeps the key; deleting removes it from rules, fixes and results. At most 30. | `GET/POST/PATCH/DELETE /api/v1/categories` |
| 3.3 | Re-apply automatically | Each job records the ruleset it was classified with (`<built-in version>/<user revision>`). Any change to rules or categories raises the user's revision and queues a background re-classification of **all** the user's results; a new built-in version does the same the next time a job is opened. Re-classification works per distinct title and updates rows in bulk; fixed people keep their fix. The UI shows "Applying your rules..." and refreshes when done. | A rule created on one file changes matching people in every file, including later uploads; idempotent; tested on the real export size |
| 3.4 | Try a title | `POST /api/v1/rules/preview`: what a title gets from the built-in rules, from the user's rules, and which rules matched; with a job, how many of its connections a draft rule would match. | Shown live in the rule editor |
| 3.5 | "Fix by title" becomes a rule | The Unrecognised titles list creates an exact-title rule instead of one-off fixes, so a stranger with that title in a later export is covered too. The built-in rules are listed read-only so users can see what they extend. | `POST /jobs/{id}/categories/by-title` removed |
| 3.6 | Company names | `company_key`: lower-cased, punctuation removed, legal suffixes dropped (Inc, LLC, Ltd, Limited, (Pvt.) Ltd, Private Limited, Corp, GmbH, PLC, Co...). "Acme", "Acme Inc." and "ACME (Pvt) Ltd" group together; the exact-company filter uses the same key. Backfilled by migration. | Unit tests; Companies tab groups them |

## 15. Phase 4: chat about your results, and research a person

Requested on 4 December 2026. The first use of a language model in ConnectIQ, kept narrow on purpose.

**What the model may do.** Read the results you already have, through four read-only tools that call the existing
queries (owner-scoped, one job at a time): `search_connections` (the same filters as the results table, at most 20
people per answer), `get_person`, `overview` (category and seniority counts) and `top_companies`. The model never
classifies, never writes, and never sees emails: the tools don't return them. It answers in plain text; the screen
also shows which filters each lookup used, so every answer can be checked against the table.

**Research.** Only when you press Research on a person (a chat card, or any name in the Connections table). The
server searches the web (Tavily) for `"name" "company"` (once more without quotes if nothing matches) and for the
company. Each result is checked in code (`assist/matching.py`) before the model sees it: about the person only if it
names them (first and last name together) and their company, or is their own profile page; about their company
only if it names the company as whole words AND is linked to a confirmed person page (same website, or it names the
person), since many companies share a name. Unlinked company pages are returned as "possible" too. Same-name results without the company are returned as "possible", never
summarized. Missing or generic companies (Self-employed, Confidential...) can't confirm anyone. The model writes
two short paragraphs (the person, the company) citing numbered sources, and is told to keep to professional facts.
The model can't browse on its own.

**Cards.** Every person the answer names gets a card with Research, in the order named: people the tools returned,
and people the model named from earlier answers (found by full name in this file). If it names nobody, the people
the tools returned are shown.

**Provider.** Off by default (`ASSIST_PROVIDER=off`). Options:

| Provider | Setting | Why |
| --- | --- | --- |
| Groq (recommended) | `ASSIST_PROVIDER=groq`, `GROQ_API_KEY` | Free tier without a card; doesn't train on API data and offers zero data retention (turn it on in Groq's Data Controls) |
| Ollama (fully local) | `ASSIST_PROVIDER=ollama`, `OLLAMA_MODEL` | Nothing leaves the computer; needs Ollama installed and a model pulled |
| Tavily (research) | `TAVILY_API_KEY` | 1,000 free searches a month; research is off without it |

Not used: free Gemini and free Mistral, whose free tiers use your inputs to improve their models, which isn't
acceptable for other people's names and jobs.

**Limits.** 5 model steps per question; 120 questions an hour and 30 researches a day per user (Redis counters;
they fail open if Redis is down); 60 s per model call. Chat history lives only in the browser tab; nothing is stored
on the server. Logs record tool names and counts, never message text.

| # | Done when |
| --- | --- |
| 4.1 | `GET /api/v1/assist/status`; `POST /api/v1/jobs/{id}/assist/chat` runs the tool loop and returns the reply, the lookups made and the people shown |
| 4.2 | `POST /api/v1/jobs/{id}/assist/research` returns a summary with numbered sources, only for the owner's connection |
| 4.3 | Tests with a scripted fake model and a fake search: tool use, no emails reach the model, step and rate limits, ownership, provider errors as plain messages, assistant off |
| 4.4 | A Chat tab: messages, the lookups behind each answer, person cards with Research, an explanation when the assistant is off |
| 4.5 | `docker compose exec api python -m app.modules.assist.check` confirms the configured model can call a tool, and that research works when a Tavily key is set |

## 16. Phase 5: what you know about each person, kept across exports

Requested on 18 December 2026: keep per-person details (country and other outreach information) in ConnectIQ, and import a
newer LinkedIn export as an update, not a replacement, keeping enrichment, notes, scores, contact history and outreach status.
Built and verified on 19 December 2026 (section 12).

**Identity.** Everything is keyed by the owner and the normalized profile URL (`profile_key`), the key that already matches people
across uploads (category fixes, Changes). Records live in `people` and `contact_events`, not on a file's rows, so a newer export
shows them for everyone it still contains, people who left keep theirs, and deleting an upload deletes none of them. A row without a
profile URL can't have saved details (422 `people.no_profile_url`). Nothing here is sent to the assistant.

| # | Feature | Design |
| --- | --- | --- |
| 5.1 | Saved details | Status (Not contacted, To contact, Contacted, Replied, In conversation, Not interested, Do not contact), score 0 to 100, country, city or region, up to 10 tags, notes (5,000 characters), next follow-up, last contacted. `PUT` replaces the record; `DELETE` forgets it and its history. |
| 5.2 | Contact history | Date, channel (LinkedIn, email, call, meeting, other), direction (I contacted, they replied), optional summary; at most 500 per person. Logging one moves "last contacted" forward and moves Not contacted or To contact to Contacted (a reply: to Replied, also from Contacted); any other status is the user's choice and is kept. Deleting the latest contact recalculates the date from the rest. |
| 5.3 | On the results | Each row carries a summary (status, country, score, tags, follow-up, last contacted, whether there are notes; not the notes). Filters `status`, `country`, `tags`, `follow_up_due` (today or earlier, excluding Not interested and Do not contact), `has_notes`; sort by `follow_up`, `last_contacted`, `score`. The person table is joined only when one of these is used. |
| 5.4 | Outreach summary | `GET /jobs/{id}/people/summary`: people per status in this file (nothing saved counts as Not contacted), with a saved record, follow-ups due, and saved people not in this file. |
| 5.5 | Export | Eight more columns (Country, Location, Status, Score, Tags, Next Follow-up, Last Contacted, Notes), formula-safe, named so the import reads them back. |
| 5.6 | Import as an update | `POST /people/import`: a CSV with a profile URL column (also `in/<slug>` keys) and any of the columns above under common names (Verified Location, Outreach Status, Priority Score, Follow-up On, Sent At...). Only adds: an empty or placeholder cell (n/a, unknown, not shown) never clears anything; notes are appended unless already there; tags are added; last contacted only moves forward; a "Not contacted" status never undoes a saved one; status words like Sent, Waiting, Active conversation or DNC map to the statuses, anything else is reported and left alone. People not in any file yet are saved and show up when a later export contains them; a row with nothing to save but the URL makes no record. Re-importing the same file changes nothing. The answer counts rows, added, updated, unchanged, skipped and problems by code; messages never quote cell values. |
| 5.7 | Screens | Connections tab: a Status column with a details button, Country, Follow-up (due ones highlighted), Score and Tags columns; an Outreach bar (status counts that filter, follow-ups due, country, tag and notes filters, Import details). A details drawer edits the record and the contact history. |

## 17. Phase 6: one record per person and per company, with provenance

Requested on 19 December 2026 as the first milestone of the career CRM ([docs/career-crm-plan.md](docs/career-crm-plan.md), Part E).
Built and verified on 19 December 2026 on `feature/career-crm`.

**Product definition.** ConnectIQ is a LinkedIn-focused career intelligence and relationship management platform that helps users
understand their LinkedIn network, discover opportunities, prioritize valuable connections, manage conversations, and build
meaningful professional relationships.

| # | Feature | Design |
| --- | --- | --- |
| 6.1 | Canonical contacts | `contacts`: one per (owner, `profile_key`). Upload rows (`connections`) stay the untouched original import and point at their contact (`contact_id`); `contacts.latest_connection_id` is the newest row by upload order. Rows without a profile URL stay unlinked and are never merged by name. Saved details (`people`) and contact history (`contact_events`) now carry `contact_id` (NOT NULL, cascade). Deleting an upload never deletes a contact: it moves to its newest remaining row, or keeps its last known values. |
| 6.2 | Companies | `companies`: one per (owner, `company_key`), named by its most common spelling; contacts point at it. Headquarters, industry, website and size are separate fields, empty until researched, and never used as a person's location. |
| 6.3 | Import batches | `import_batches`: one per processed file (kind, file name, rows, new / known / unlinked counts, how many positions, companies and emails changed). Kept when the upload is deleted, marked removed. |
| 6.4 | Provenance | `contact_facts` per field (position, company, email, country, city): value, status (manually verified, verified, unverified, inferred, unknown), source (import, user file, manual, inference, research, llm, provider, archive), confidence, note, `evidence` link, superseded_at. The import is an implicit candidate (unverified). Ranking: yours > verified > unverified > inferred; newest wins within a rank. A newer unverified-or-better value that disagrees with the shown one makes the field **conflicting**; the shown value does not change. Guesses (inference, llm) must be "inferred" (database CHECK and code); a confidence never raises a guess. Resolved values and per-field states are stored on the contact for filtering. |
| 6.5 | Audit | `audit_logs` (append-only): imports applied and removed, contacts created, values recorded and withdrawn, the migration, with actor and request id. |
| 6.6 | API | `GET /contacts` (search, categories, seniority, company, country, has email, missing field, field state, in latest import; sort; paging), `GET /contacts/{id}` (fields with candidates and conflicts, every import row, saved details, audit), `POST /contacts/{id}/facts` (your value, or "checked, not known"), `DELETE /contacts/{id}/fields/{field}` (withdraw yours), `GET /companies`, `GET /companies/{id}`, `GET /import-batches`, `GET /dashboard` (counts from the database only). Result rows carry `contact_id`. Everything else is unchanged. |
| 6.7 | Migration 0005 | Builds batches, companies and contacts from existing uploads, people and history; links rows; moves saved country and location into facts (source manual, unverified: they were never marked verified); makes `contact_id` required on people and history. Fully reversible. On the live database: 5,928 contacts, 3,910 companies, 190 emails, 0 unlinked rows. |
| 6.8 | Screens | A sidebar with the 11 sections. Dashboard, Connections (filters kept in the URL), contact page (each value with its state, source, history and conflicts; Set, Confirm, Use this, Undo), Companies and a company page, Settings (the existing upload and analysis workspace unchanged, plus import history). The other seven sections say which phase builds them and show no numbers. |

Not changed yet: category fixes are still keyed by `profile_key` (not `contact_id`); `people.country` and `people.location` are still
written alongside the facts during the transition; the per-upload `/jobs/{id}/...` endpoints stay for the Settings workspace.

## 18. Phase 7: LinkedIn archive import, matching by profile URL, review queue

Built and verified on 19 December 2026 on `feature/archive-import` (branched from `feature/career-crm` once Phase 6
passed CI). No LLM calls.

| # | Feature | Design |
| --- | --- | --- |
| 7.1 | Safe reading | `archive/reader.py`: the ZIP is read in memory, never extracted; member names are only compared. Encrypted members, more than 2,000 files, any member over 50 MB or 120 MB in all are refused, whatever the ZIP headers claim. Only `Connections.csv`, `messages.csv`, `Invitations.csv` are read; `Saved_Items.csv`, `Jobs/Job Applications.csv`, `Jobs/Saved Jobs.csv`, `Company Follows.csv` are counted for later phases. Upload limit 60 MB (`MAX_ARCHIVE_MB`, also in nginx and the body-size middleware). |
| 7.2 | Preview, then apply | `POST /archive-imports` stores a preview (counts only) and the three files, nothing else. `POST /archive-imports/{id}/apply` imports; `DELETE` discards a preview. The raw files are deleted once applied or discarded. The same archive uploaded twice is one import. An archive whose owner can't be told is refused (sent vs. received would be guesses). |
| 7.3 | Owner and direction | The owner is the profile in at least 90% of conversations (else the inviter of every outgoing invitation). A message is outbound when its sender is the owner's URL, or has no URL but the owner's name. |
| 7.4 | Matching | A participant is linked to a contact only by exact normalized profile URL. Everyone else goes to `match_reviews`: "not a connection" (URL, no contact) or "no profile URL". A contact with exactly the same name is offered as a suggestion, never linked automatically. |
| 7.5 | Review queue | Link to a contact (a URL-keyed person is linked in every conversation), add as a contact (only with a profile URL; `origin = archive`), or dismiss. A newer connections import re-matches waiting people and invitations by URL and closes their reviews (`resolved_by = auto`). |
| 7.6 | Idempotency | Conversations are unique per (owner, LinkedIn conversation id); messages and invitations per (owner, fingerprint of their source row). Re-applying or importing a newer archive adds only what is new. |
| 7.7 | Relationship summary | `contacts.messages_sent`, `messages_received` (only messages the person sent), `first_message_at`, `last_message_at`, `last_reply_at`, refreshed by SQL after every apply, link and re-match. |
| 7.8 | Connections.csv | Same file as an earlier upload (sha256): recognized, not imported again. Otherwise previewed (new / known people, changed positions, companies, emails) and imported through the normal job, unless you untick it. |
| 7.9 | API | `/archive-imports` (POST, GET list, GET one, POST apply, DELETE), `GET /match-reviews?status=`, `POST /match-reviews/{id}/resolve`, `GET /contacts/{id}/history`; contacts list gains `has_messages`, `replied`, sort `last_message` and `messages`; the dashboard gains a `messages` block. |
| 7.10 | Migration 0006 | New tables `archive_imports`, `archive_files`, `conversations`, `conversation_participants`, `messages`, `invitations`, `match_reviews`; `import_batches.archive_import_id`; the contact summary columns. Changes no existing row; fully reversible (tested). |
| 7.11 | Screens | Settings > LinkedIn archive (upload, preview, apply / discard, past imports), Settings > Review matches, a "LinkedIn messages" card on the contact page, a messages filter and "Last message" column on Connections, and a messages card on the dashboard. |

**The real archive (1 December 2026), checked on a throwaway copy of the database, not applied to the live account:**
1,466 messages in 501 conversations (947 sent, 519 received), 2,894 invitations; 417 people linked by exact profile URL
(one more than the first inspection, which didn't decode a percent-encoded URL), 90 to review (16 not connections, 74
with no profile URL, 1 with a same-name suggestion), 2,230 invitations linked; Connections.csv recognized as already
imported. Applying again and re-uploading changed nothing.

Not done yet: applying runs inside the request (about 1.5k messages and 2.9k invitations take a few seconds; a much
larger archive would need the worker); attachments are only flagged, not stored; the four later-phase files are counted,
not imported; category fixes are still keyed by `profile_key`.

## 19. Phase 8: daily objectives and explainable, objective-specific scoring

Built and verified on 19 December 2026 on `feature/priorities-scoring` (branched from `feature/archive-import` once
Phase 7 passed CI). Deterministic Python only: no LLM, no paid lookups. Company research and person research (the
other half of the directive's Phase 8) wait for a decision on which sources to use.

| # | Feature | Design |
| --- | --- | --- |
| 8.1 | Objectives | 12 built-in objectives in `priorities/objectives.py` (remote jobs in Pakistan, international remote, full-time, part-time, freelance/contract, founders, recruiters and hiring managers, referrals, consulting clients, startup collaborators, follow up with existing contacts, expand your network). Each is data: dimension weights, points per role category and seniority, title words, and how to find candidates. |
| 8.2 | Daily objective | One per owner and day (`daily_objectives`): main and optional second objective, target countries, industries, company types, work arrangement, notes. The day is the browser's local date. A new day is pre-filled from the last one. |
| 8.3 | Two stages | Stage 1: one SQL query finds candidates (role category, seniority, title pattern, conversation or not) and leaves out anyone marked do-not-contact or not interested. Country never removes anyone. Stage 2: `priorities/engine.py` scores each candidate. |
| 8.4 | Four dimensions | Objective fit (role, title words, target country, industry, company size), opportunity (seniority, a current company), relationship (replies, messages, recency, how long connected), evidence (how much of what the score uses is known). Each signal belongs to one dimension, so nothing counts twice. The role counts for at most 85 points of fit, so preferences can still change the order. |
| 8.5 | Explanations | Every score stores the factors that raised and lowered it (with points and the field they came from), what was missing, confidence, a suggested next step, the model version and the time. Unknown country is listed as missing and never counted against anyone; a company's headquarters is its own, smaller signal and never stands in for where the person lives. |
| 8.6 | Confidence | Low with conflicting information or little evidence; high only with plenty of evidence and a verified position or company. Data that only comes from the LinkedIn export tops out at medium. |
| 8.7 | Versions and history | `scoring_models` are versioned per owner and objective; a stored version is never edited (`POST /priorities/models/{objective}` adds the next one). Each contact has at most one current score per objective (partial unique index); a new version or new data replaces it and the old one stays as history. |
| 8.8 | Change detection | Each score stores a hash of its inputs (contact data, weights, preferences, engine version, month). A run rescores only contacts whose hash changed. Runs for one owner are serialized with an advisory lock. |
| 8.9 | Missing information | The ranking reports how many candidates lack each field and can be filtered to one, best-ranked first, so filling in the top of that list helps most. |
| 8.10 | API | `GET /priorities/objectives`, `GET/PUT /priorities/day?date=`, `POST /priorities/runs`, `GET /priorities/ranking?objective=` (confidence, missing, search, sort by score or dimension), `GET /contacts/{id}/scores`, `GET/POST /priorities/models/{objective}`. |
| 8.11 | Migration 0007 | New tables `daily_objectives`, `scoring_models`, `score_runs`, `contact_scores`. Changes no existing row; fully reversible (tested). |
| 8.12 | Screens | Daily Priorities (objective form, ranking with filters and an explanation per person, a switch between main and second objective) and a "Priority scores" card on the contact page. Imports moved from Settings to the Dashboard (Import data: archive, connections CSV, review matches, history); Settings keeps rules, categories and the assistant. |

**On the real contacts (a throwaway copy of the database):** a first run takes 0.3 to 4 seconds per objective (505
founder candidates to all 5,928 for "expand your network"), a rerun with nothing changed 0.07 to 0.7 seconds, a ranking
page 10 to 50 ms. No contact has a country, so "Remote jobs in Pakistan" and "International remote jobs" rank the same
people until countries are filled in; the missing-information filter lists them best-ranked first. With the archive
applied on that copy, "Follow up with existing contacts" finds the 417 people you've messaged and new messages rescored
only the contacts they touched (379 of 4,856 for referrals).

Not done yet: company intelligence and person research; editing weights in the app (the API exists); scores are a
prioritization, not a measured probability, and the evaluation set (precision@K and so on) needs people you've reviewed.

## 20. Phase 9: outreach CRM, approval-bound drafts, follow-ups

**Purpose.** Track every conversation you start with a person, with the messages you drafted, approved, sent and
received, and know when to follow up. ConnectIQ never sends a message: you approve a draft, send it yourself (copy it,
or open their LinkedIn or your email app), then mark it as sent.

**Data (migration 0008, new tables only).**
- `outreach_records`: many per contact. Purpose (job, referral, freelance, consulting, collaboration, networking,
  follow-up, other), channel, status (the 14 statuses of the directive), next follow-up date, follow-up count, last
  contacted and last response, response (none, positive, neutral, negative), notes, closed time.
- `outreach_messages`: the thread. Direction, state (draft, approved, sent, received), body, source (manual or
  template), approved and occurred times. Constraints: an inbound message is always "received"; a message can only be
  "sent" if it was approved (`state <> 'sent' or approved_at is not null`). Sent and received messages can't be edited
  or deleted.

**Rules.**
- One open outreach per person and purpose: starting a second returns 409 with the existing one's id, and the UI opens
  it. A different purpose, or after the first is closed, is allowed.
- Drafts from templates use only what is known (first name, position, company) and leave the rest in [square brackets];
  a draft with brackets left can't be approved. Editing an approved draft takes the approval away.
- Marking a message as sent sets "awaiting response" and schedules a follow-up: 5 days after the first message, 7 after
  the first follow-up, 14 after the second. After two follow-ups the suggested step is to consider closing.
- "Follow-up due" is computed (waiting, and the date has come), never stored, so it can't go stale.
- Logging a reply clears the follow-up date; a positive reply sets "interested", a negative one "not interested".
- Sent messages and replies are also written to the contact history (Phase 5), so the person's status and last
  contacted date, and the dashboard, stay in step.
- "Do not contact" on an outreach also marks the person; no new outreach or sent message is then allowed.
- An outreach can be deleted only if nothing was sent or received; otherwise it is closed and kept.

**Follow-ups page** (`GET /follow-ups?today=`): overdue, due today and the next 7 days, from outreach and from
follow-up dates saved on people; replies the LinkedIn archive shows that you haven't logged; and conversations where
they wrote last in the past 6 months with no open outreach. Nothing here is a separate task list.

**API.** `/api/v1/outreach` (list with status, purpose, contact, search; create), `/outreach/{id}` (get, update,
delete), `/outreach/{id}/drafts`, `/outreach/{id}/messages/{mid}` (edit, delete a draft), `.../approve`, `.../sent`,
`/outreach/{id}/replies`, `/outreach/options`, `/follow-ups`. Every route is owner-scoped; another user's record is
404. The client sends its local date, as Daily Priorities does.

**Frontend.** Outreach CRM page (pipeline counts, filters, table, drawer with the thread, draft editor, approve, copy,
"I sent it", log reply, status and follow-up date), Follow-ups page, an Outreach card on each contact page, "Start
outreach" on Daily Priorities rows, and outreach numbers on the dashboard (open, sent, replies, response rate,
follow-ups due and overdue, drafts to approve, meetings, opportunities).

## 21. Phase 10: opportunities and applications, saved posts and research, resumes, analytics

**Purpose.** Keep every opportunity and job application in ConnectIQ instead of a spreadsheet: where it stands, which
resume went out, what to do next and by when. Keep saved LinkedIn posts, articles and research notes next to the people,
companies and opportunities they are about. Show what you did over a period, what AI use cost, and how good the Daily
Priorities suggestions are, measured against your own judgments.

**Data (migration 0009, new tables plus one nullable column).**
- `opportunities`: kind (job, full-time, part-time, contract, freelance, consulting, collaboration, referral, other),
  title, company (shared `companies` row, matched the same way as contacts), contact, country, work arrangement,
  posting link, status (saved, interested, preparing, applied, interviewing, offer, accepted, rejected, withdrawn,
  archived), how you applied, resume, found, applied and deadline dates, next action and its date, notes, source
  (manual, LinkedIn archive, research), closed time. A LinkedIn job link gives an external key (`linkedin-job:<id>`),
  unique per owner, so the same job is never tracked twice.
- `interview_stages`: name, when, outcome (scheduled, waiting, passed, not passed, cancelled). The first stage moves an
  opportunity that is saved, interested, preparing or applied to interviewing.
- `resume_versions`: name (unique per owner, case-insensitive), what it is for, a link to the file (the file itself is
  not stored), notes, one default.
- `saved_items`: kind (post, article, job post, research, note, other), title, link (a LinkedIn post link gives a
  unique external key), author, summary, your notes, saved time, links to a contact, company and opportunity.
  Research results are saved here automatically, with their cited sources.
- `usage_events`: one row per model call or web search: feature (chat, research, content), provider, model, token
  counts, success. Counts only, never prompts or answers. Written in its own transaction so a failure never breaks the
  feature that used the model.
- `ranking_feedback`: your judgment of a ranked person for an objective (worth contacting or not), with the score and
  model version at that time. One per owner, objective and contact.
- `outreach_records.opportunity_id`: outreach can be about an opportunity.

**Rules.**
- Setting an applied date in the form moves saved, interested or preparing to applied; an applied status without a
  date gets today. Closing statuses set the closed time; reopening clears it.
- A next action is overdue when its date has passed and the opportunity is open; this is computed, never stored.
- The LinkedIn archive (Phase 7) now also imports Job Applications (as applied, method LinkedIn, with the resume file
  name as a resume version), Saved Jobs (as saved) and Saved Items (as saved posts). Already tracked jobs and posts are
  skipped by their external key. An archive that was applied before reopens when it has new career rows. Applicant
  email, phone and question answers in that file are never read.
- Estimated cost uses the prices in `.env` (`LLM_PRICE_INPUT_PER_MTOK`, `LLM_PRICE_OUTPUT_PER_MTOK`,
  `SEARCH_PRICE_PER_CALL`); without them no cost is shown for any period that had usage.
- Ranking quality: precision, recall and NDCG at 10 and 20, over the people you judged only, per objective and per
  model version, with outcomes for the top of the list (reached out, replied, led somewhere). Below 5 judgments the
  page says the numbers mean little. These measure the ranking, not the chance of a job.

**API.** `/api/v1/career/options`; `/resumes` (list, create, update, delete); `/opportunities` (list with status,
kind, search, open only, applied only, company, contact, resume; create; status counts), `/opportunities/{id}` (get,
update, delete), `/opportunities/{id}/stages` and `/stages/{sid}`; `/saved-items` (list with kind, search, contact,
company, opportunity, no notes yet; create, update, delete); `/analytics?today&since&until&country` (weekly
buckets, funnel, kinds, resumes, purposes, AI usage, countries; at most two years); `PUT
/priorities/feedback/{objective}/{contact_id}`; `GET /priorities/evaluation/{objective}`. The dashboard gains career
and research blocks. Every route is owner-scoped.

**Frontend.** Opportunities page (pipeline counts, filters, table with overdue next actions, drawer with the form,
interview stages and linked outreach), Saved posts and research page, Career and resume page (resume versions and how
far applications with each got), Analytics page (date range and country, stats compared with the previous period,
messages by week, opportunity funnel, outreach by purpose, suggestion quality, AI usage), two dashboard cards, an
Opportunities and research card on each contact page, and Worth contacting buttons on Daily Priorities rows.

## 22. Country detection and company research (between Phases 10 and 11)

Why: LinkedIn's connections export has no country and no industry, so after the December 19 import none of 6,317
contacts had a country and none of 4,310 companies an industry or headquarters. Ranking already scored both; it had
nothing to score.

- **Countries in job titles** (`enrichment/geo.py`, `countries.py`): a fixed list of countries, codes in capitals
  (UK, UAE, KSA, USA) and unambiguous cities. A title naming one country gives the contact an `inferred` country
  (and city) from source `inference`, with the words found as the note. Two countries, or none, give nothing. Words
  that are also names or US states (Jordan, Georgia, Mexico as in New Mexico, Austin, Milan) and cities in two
  countries (Hyderabad, Birmingham) are never matched. A company name naming a country ("Telenor Pakistan") gives
  the company an inferred headquarters country, never the person's country. Runs after every connections import and
  on demand; each run replaces only its own earlier guesses, so a changed title drops the old guess.
- **Company facts** (`company_facts`, migration 0010): the same provenance rules as contact facts. Resolution: yours,
  then verified, unverified, inferred; newest on a tie; `conflicting` when two of the same strength disagree. A
  source's newer fact replaces only its own older one; you can confirm, correct ("not known" included) or withdraw.
  Facts are the only writer of a company's industry, headquarters, website, size and description.
- **Company research** (`enrichment/research.py`, `service.py`, Celery task `enrichment.research_companies`): the
  companies most of your contacts work at (default: top 300 with at least 2 contacts; self-employed, freelance and
  similar skipped). Step 1, one model call per 20 company names: only names are sent, never people, titles or
  messages. Answers are checked against fixed lists (28 industries, size bands, known countries, a domain pattern);
  anything else is dropped, and every value is `inferred` from source `llm`. Step 2, optional: one web search per
  company, then one model call that may use only those results; a value is `unverified` (source `research`) only
  when it cites one of the result URLs, with the snippet as evidence. One batch per task, committed per batch; a
  quota error stops the run and keeps what was found; starting again resumes. Every call is counted on Analytics
  (feature `enrichment`).
- **Ranking**: countries are compared by canonical name, so a target of "UAE" matches "United Arab Emirates"
  (engine version 2). Daily Priorities offers the research industries and the country list, and a person with an
  unknown country has an "Add" button that saves your value after you check their profile yourself.
- Pages: a "Fill in countries and company details" panel on Companies (coverage, the free title check, research
  with its cost shown before starting, progress and Stop), and a details card on each company with every source.

## 23. Public-profile lookup (Bright Data)

Why: LinkedIn's export has no location, and only a few job titles name one, so a person's country stayed unknown
for almost everyone. You decided on 2026-12-20 to read public profiles through Bright Data, replacing the earlier
"no LinkedIn scraping" line; your own LinkedIn account, cookies and browser are never used.

- **Client** (`enrichment/brightdata.py`): Web Scraper API, dataset "LinkedIn profiles, collect by URL"
  (`gd_l1viktl72bvl7bjuj0`): trigger a batch of URLs, poll progress, download the snapshot. Only profile URLs are
  sent. Rate limits and outages are waited out; a refused key or an empty balance stops the run.
- **Runs** (`enrichment/profiles.py`, task `enrichment.lookup_profiles`, migration 0011): you choose the top N of a
  Daily Priorities ranking, or one contact. People already looked up, or whose country you confirmed, are skipped
  unless you ask to redo. One step per task (trigger, check, save); progress is saved after every step.
- **What is kept**: the country (from the profile's country code, else its location text) and the city, as
  `unverified` facts from source `provider`, with the profile URL as evidence and the location text as the note. A
  later lookup replaces only an earlier lookup's facts; your values stay ahead. Nothing else from the profile is
  stored. Each profile Bright Data reads is counted on Analytics (kind `profile`); failed pages are free.
- Pages: a lookup box above each ranking on Daily Priorities (count and, with a price set, cost before you start;
  progress and Stop), and "Look up location" on a contact's page.

## 24. Audit: countries, filters and the app shell

**Countries.** `app/core/countries.py` holds all 249 ISO 3166-1 countries (alpha-2, alpha-3, one display name each)
and the aliases people and providers use. `normalize()` turns "Pakistan", "pakistan", "PK", "PAK" and "Islamic Republic
of Pakistan" into "Pakistan", and anything that isn't a country (a city, a company, "Remote") into None. Before, the
detector knew 127 countries and a value you typed was stored as written.

- Stored values are the display names. Every distinct country value in the live database (156: people, their facts,
  company headquarters) was checked against the list, and all already matched, so no data needed repair.
- A country you type for a person or a company HQ is stored by its standard name, or refused with
  `country.unknown` (422), never stored as text. Daily Priorities' target countries do the same; an opportunity's
  country is standardized when it is a country and kept as written when it is a region ("Europe", "Remote").
- Provider codes (Bright Data's `country_code`) and the older detection helpers use the full list.

**Filters.** The people list filters on the person's resolved country only, by exact standard name: a person who
works at "Pakistan Telecom" in the UK is not "in Pakistan". A filter value that isn't a country is refused (422) rather
than widened into a text search. New filters: industry (their company's), outreach status (including "never
contacted"), connection date range, and email; `GET /contacts/facets` serves the options with counts from the same
data the filters match, and `GET /countries` the full list.

**Search.** Global search reads a country question as a country, deterministically (no AI): "people from Pakistan",
"contacts in PK" and "recruiters in Pakistan" (country plus title words) return only people whose country is Pakistan,
and the response says how it read the words (`interpreted_as`). A bare "Pakistan" also lists companies based there.
Short words such as "AI", "IT" and "ML" are never read as country codes. Anything that doesn't name a country stays a
text search. The assistant's `search_connections` tool has the same exact `country` argument and refuses an unknown
country instead of searching text.

**App shell.** The sidebar and header stay fixed and only the main area scrolls; the sidebar scrolls on its own only
when its items don't fit, can be collapsed (remembered), and becomes a drawer below 992px. A new page starts at its
top. One theme (neutral ramp, one accent, one radius scale) is set once in `main.tsx`. Checked in the browser at
desktop, a 420px-tall window, tablet and phone widths: the window itself never scrolls, the sidebar and header stay
at the top while the page scrolls, nothing overflows sideways, and modals stay inside the screen.

**Removed.** `features/placeholder/ComingLater.tsx`, which nothing used. The per-upload CSV workspace stays: it is
where a Connections CSV is imported and where the assistant chat lives.

## 25. Phase 12: Content Studio

Plan, write and review LinkedIn posts in ConnectIQ instead of a spreadsheet. Publishing stays manual: ConnectIQ never
posts anything.

- **Data.** Migration 0013 adds `content_posts` (title, body, category, status, planned date, notes, published date
  and link, revision number) and `content_revisions` (every saved version and status change, numbered per post).
  Statuses: idea, draft, planned, ready for review, approved, published, archived. Planned and approved need a date;
  marking a post published stamps the date, and moving it back clears it.
- **API.** `/content/options`, `/content/overview` (next post and this week's counts), `/content/calendar` (up to 62
  days), `/content/posts` with filters, create, edit, delete, restore a revision, and `/content/posts/{id}/improve`.
- **Improve with AI** returns a suggestion only. The original stays as it is until you choose "Use this version",
  which saves a new revision marked as from the assistant, so it can be restored.
- **Assistant.** A `linkedin_posts` tool answers "what is my next post", "this week's planned posts", "Friday's post"
  and searches, quoting the saved text. It never writes a post of its own.
- **Search.** Global search includes posts (title, body, notes).
- **Page.** Content Studio: week board (each day plus a "Not scheduled" column), month calendar and a filterable list;
  the editor has Write, Improve with AI and History tabs.

## 26. Redesign: one layout and a description for every page

- **Page registry.** `frontend/src/app/pages.tsx` lists every page once, with its title, a one-sentence description,
  icon and menu group (Today, Network, Career, Content, Insights). The sidebar, the page headers and the menu tooltips
  all read from it, so a page can't drift from its description.
- **Headers and sections.** Every page opens with `PageHeader` (title, description, its actions on the right), and
  every card has a title with one quiet line saying what it is for (`Section` / `SectionTitle`).
- **Sidebar.** Grouped, tighter rows; Settings pinned at the bottom; nothing is highlighted on pages outside the menu
  (Search).
- **Dashboard.** Rebuilt around today: what is due or overdue (linked), shortcuts (people to contact, follow-ups,
  drafts awaiting approval, next LinkedIn post), outreach and job-search numbers, your network and how sure its facts
  are, LinkedIn messages and research, then imports. Every number that has a list behind it links to that list.
- **Colour.** Count badges are grey; only overdue is red.
- **Settings** describes what it holds: categories and rules, and the optional AI assistant.
- Checked in the browser on every page at desktop, tablet and phone widths: no sideways overflow, the mobile menu
  drawer works.

## 27. Cities, and countries from sources only

- **One spelling per city.** `geo.standard_city` turns "Lahore District", "Islāmābād", "Karachi Division" and
  "Greater London" into Lahore, Islamabad, Karachi and London. Known cities get their standard name; others keep
  their own words without administrative suffixes or macrons. A province given instead of a city ("Punjab") is no
  city. Applied when a person's values are resolved, so every source is spelled the same, and two spellings of one
  city are not a conflict. The facts themselves (the evidence) keep the words the source used.
- **Connections** has a City column, sort and filter (`city=`), with the cities of the chosen countries and their
  counts in `GET /contacts/facets` (`cities`).
- **No guessed countries.** A job title ("Engineer, Lahore") no longer sets a person's country or city: the rule
  that read titles ran again on every import and brought its guesses back, so it now only retires them (kept in each
  person's history). It still reads company names ("Telenor Pakistan") for a company's headquarters. Every person's
  country now comes from their own public LinkedIn profile, research, or you.

## 28. Model fallback

- **One model running out no longer stops the AI.** `assist.provider.Chain` tries the main model, then each fallback
  in `ASSIST_FALLBACKS` ("provider:model", comma separated), within the same request. Default:
  `groq:openai/gpt-oss-20b,groq:qwen/qwen3.8-27b`. Groq's free limits are per model, so another Groq model usually
  still has quota when the main one is used up. OpenRouter, Cerebras, Gemini and Mistral can be added with their key;
  a provider without a key is skipped.
- A model that fails rests for a while (its own retry-after on a quota error, 30 s when down or slow, an hour on a
  bad key) and the others are tried first; when all of them rest they're tried anyway, soonest first. Only when
  every model fails does the request fail, with a used-up quota reported with the soonest retry.
- Usage records name the model that actually answered. Settings > Assistant and research lists the models in order
  and shows which are resting (each process, the API and the worker, keeps its own rest times).
- `python -m app.modules.assist.check` tests every model in the chain, not only the main one.
- **Gemini** (`GEMINI_API_KEY`): tested models that call tools well are `gemini-2.5-flash` and
  `gemini-flash-lite-latest`, e.g. `ASSIST_FALLBACKS=groq:openai/gpt-oss-20b,gemini:gemini-2.5-flash,
  gemini:gemini-flash-lite-latest,groq:qwen/qwen3.8-27b`. Gemini returns a thought signature with each tool call and
  refuses the next step without it, so tool calls keep it (`ToolCall.extra`) and send it back to Gemini only.

## 29. Next phases

- Phase 11 is done (activity log, My Work, global search, activity report; PR #8).
- Phase 12 is done (Content Studio) with the redesign above.