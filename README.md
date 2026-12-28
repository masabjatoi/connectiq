# ConnectIQ

ConnectIQ is a LinkedIn-focused career intelligence and relationship management platform that helps users understand their
LinkedIn network, discover opportunities, prioritize valuable connections, manage conversations, and build meaningful
professional relationships. It is being built in phases; the plan is in [docs/career-crm-plan.md](docs/career-crm-plan.md).

Since Phase 10, Opportunities tracks every job, contract, referral and collaboration, and every application: status,
applied date, how you applied, which resume, interview stages and the next action, with overdue ones in red. Importing
your LinkedIn archive brings in your job applications, saved jobs and saved posts. Saved posts and research keeps posts,
articles and research notes linked to people, companies and opportunities; Career and resume shows how far applications
with each resume got; Analytics shows what you did over any period, what AI use cost, and how good the Daily Priorities
suggestions are against your own "worth contacting" judgments.

Since Phase 9, the Outreach CRM keeps every conversation you start with a person: drafts you edit and approve, the
messages you sent (you send them yourself; ConnectIQ never does) and their replies. ConnectIQ never schedules or suggests
a follow-up: writing again to someone who hasn't answered needs a reason you type in. Conversations shows your real
LinkedIn chats, one per person, together with the messages you logged. Starting a second open outreach with the same
person for the same purpose opens the existing one instead.

Saved shows your saved LinkedIn posts as a feed: author, text, pictures and link previews. LinkedIn's export holds only
their links; with a Bright Data key, ConnectIQ looks up what each public post says and keeps its own copy of the pictures.

Since Phase 8, Daily Priorities asks what you want to achieve today (for example remote jobs in Pakistan, founders, or
recruiters) and ranks your contacts for it, with the reasons for each score, what is missing, how sure it is and a
suggested next step. The same person can score differently for different objectives. Scores are deterministic and
explainable; no AI is used, and ConnectIQ never contacts anyone.

Since Phase 7 you can import the ZIP LinkedIn sends you (Dashboard > Import data): your messages and invitations are
linked to your contacts by profile URL, and anyone who can't be linked that way waits in Review matches.

Since Phase 6 there is one record per person and per company, with a sidebar (Dashboard, Connections, Companies, Settings
and the sections still to come). Every value on a person shows where it came from and how sure it is (verified by you,
unverified import, inferred guess, unknown, or conflicting); your own values always win and imports never overwrite them.

Upload a connections CSV (for example your LinkedIn export), process it, and see who is in your network:
founders, HR and recruitment people, engineers and more, with name, profile URL, position, company,
seniority and connection date. Filter, search, sort, page through and export the results as CSV, fix categories
the rules got wrong, see your network by company and in charts, and compare a new export with an older one.
Keep your own notes, outreach status, country, tags, follow-up dates and contact history per person; they carry
over to every newer export you upload.

One workflow: **Upload CSV → Validate → Process → Filter → Display results.**
No AI, no chat, no scraping. The complete plan and design are in [PLAN.md](PLAN.md).

## Run it

Requirements: Docker Desktop (or Docker Engine with the Compose plugin). Nothing else: PostgreSQL, Redis,
Python and Node all run in containers.

```bash
docker compose up --build
```

Then open **http://localhost:8080** and create an account. The setup guide on the first page takes you from an empty
account to a useful one: get your data from LinkedIn, upload it, look up where people live, research their companies and
choose a goal. Only the first two steps are needed, and it stays in the account menu as "Setup guide".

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
4. **Results**, in six tabs:
   - **Connections**: the category counts (click one to filter), a search box, more filters (including
     seniority), a sortable, paged table, the list of skipped rows with reasons, and **Export CSV** for exactly
     what is shown. The pencil next to a person's categories fixes them; the fix is kept for that person in
     every upload, including newer exports you upload later (fixed categories show in blue; "Undo my fix" reverts).
     **Outreach**: the note icon next to a person's status opens their details: status (Not contacted, To contact,
     Contacted, Replied, In conversation, Not interested, Do not contact), score, country, city, tags, next
     follow-up, notes, and a contact history ("Log contact" also updates "Last contacted" and moves an early status
     forward). The Outreach bar counts people per status (click to filter), shows how many follow-ups are due, and
     filters by country, tag and notes; the table can be sorted by follow-up and score. **Import details** reads a
     CSV with a Profile URL column plus any of Country, Location, Status, Score, Tags, Notes, Next Follow-up and
     Last Contacted, and only adds: empty cells never clear anything, notes and tags are added to yours, and a
     "Not contacted" never undoes a status you saved. Export CSV includes these columns, so you can edit an export
     in a spreadsheet and import it back.
   - **Overview**: charts of connections by category, by seniority and per month. Click a bar to see those
     people; "Show as tables" gives the same numbers as tables.
   - **Companies**: your connections grouped by company, with what they do and how senior they are. Narrow it
     to categories ("companies where I know HR people") and click a company to see its people.
   - **Changes**: after you upload a newer export, who is new and who is no longer there, matched by profile URL.
   - **Rules**: teach ConnectIQ your own way of grouping people. A rule says "when the title contains (or is
     exactly) these words, add or remove these categories" or "set this seniority level". Add categories of your
     own (Investors, Alumni...). Rules apply to every file you have uploaded and every file you upload later, to
     everyone with a matching title, and changes re-apply automatically in a few seconds. Start from the list of
     unrecognised titles ("Make a rule"), try any title before saving, and see the built-in rules your rules extend.
     A fix for one person (the pencil) still wins over any rule.
   - **Chat** (optional, off until you set it up, see below): ask about these results in plain words ("which
     founders work in fintech?", "tell me about <name>"). Each answer shows the lookups it made and a card for
     every person it names. **Research** (on a card, or the magnifier next to any name in the Connections table)
     searches the web for that person and their company.

"Open a previous file" reopens earlier results. Uploading the same file again returns the existing results.

**A newer LinkedIn export is an update, not a replacement.** Upload it like any file. Everything you saved about a
person (notes, status, country, tags, follow-up, contact history, category fixes) is keyed by their profile URL, so
it shows for everyone the new file still contains. People who are no longer in it keep their details too (the
Outreach bar says how many), and deleting an old upload never deletes them. The Changes tab shows who is new and who
is gone.

**Founders** lists the founders in your network and, separately, startup founders you don't know yet: what is publicly
known with its source, ideas, a score that says why, an approach and a drafted message you review and send yourself.
See [docs/founder-intelligence.md](docs/founder-intelligence.md).

### What gets skipped or flagged

| Situation | What happens |
| --- | --- |
| A row with no name and no profile URL | Skipped (LinkedIn exports contain such rows) |
| The same profile URL twice | The first row is kept; later ones are listed as duplicates |
| Two different people with the same name | Both kept: names are never used to merge |
| An invalid URL, date or email | That field is left empty and the row is kept, with a warning |

## The assistant (optional)

The Chat tab uses a language model that can only read your results, through the same searches as the
Connections tab. It doesn't sort or change anything, and it never sees email addresses. It is off by default.

1. Get a free API key at [console.groq.com](https://console.groq.com) (no card needed). In Groq's Data Controls,
   turn on Zero Data Retention so your questions and the names in answers aren't kept.
2. Optional, for the Research button: a free key at [tavily.com](https://tavily.com) (1,000 searches a month;
   one research uses 2 or 3).
3. Add to `.env` and restart:

   ```bash
   ASSIST_PROVIDER=groq
   GROQ_API_KEY=your-groq-key
   TAVILY_API_KEY=your-tavily-key   # optional
   ```

   ```bash
   docker compose up -d --build
   docker compose exec api python -m app.modules.assist.check
   ```

   The check asks the model to use a tool and runs one test search, and prints OK or the exact problem (wrong key,
   quota, unreachable). It never prints your keys.

**Fully local instead:** install [Ollama](https://ollama.com), run `ollama pull qwen3:8b`, and set
`ASSIST_PROVIDER=ollama`. Nothing leaves your computer except Research searches. Smaller local models follow tool
instructions less reliably than Groq's.

**What is sent where.** For each question: your question, and the name, title, company, categories and connection
date of the people the tools return, to Groq (or your local Ollama). For Research: the person's name, company and
title to Tavily, then the checked search results to the model. Answers can be wrong; check them against the table
and the sources.

**How Research avoids mixing people up.** Search engines also return other people with the same name. Before the
model sees anything, ConnectIQ keeps only pages that name the person together with their company (or their own
profile page). Company pages are used only when they're linked to that person (the same website as a page about
them, or they name them), because many companies share a name. Same-name people and same-name companies are listed
separately as "may be someone else" or "may be a different company" and never summarized. If the company in your file is missing or generic ("Self-employed",
"Confidential"), nothing can be confirmed by name alone, and Research says so. Free Gemini and free Mistral are deliberately not supported: their free tiers use inputs to improve
their models.

## Claude connector (optional)

A read-only MCP server lets Claude ask ConnectIQ about your network ("who in Dubai works in AI?") instead of
browsing LinkedIn: people by country, city, company or industry, one person's details with how sure each field
is, network breakdowns, Daily Priorities, your activity and your LinkedIn posts. It never writes and never
returns emails. Set `MCP_OWNER_EMAIL` in `.env`, then see [docs/mcp-connector.md](docs/mcp-connector.md).

## LinkedIn and the Chrome extension (optional)

ConnectIQ can publish your approved posts through LinkedIn's official API, at a time you choose
([docs/linkedin-setup.md](docs/linkedin-setup.md)), and a small Chrome extension shows what you already know about a person
([extension/README.md](extension/README.md)). Neither reads LinkedIn's pages. How it is built:
[docs/architecture.md](docs/architecture.md). Deploying, rolling back and fixing problems: [docs/runbook.md](docs/runbook.md).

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
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_SECURITY`, `EMAIL_FROM` | off | Your mail provider's details. They turn on password reset and email confirmation (see "Accounts") |
| `REQUIRE_VERIFIED_EMAIL` | `false` | `true` keeps ConnectIQ closed to an account until its address is confirmed |
| `APP_BASE_URL` | `http://localhost:8080` | The address people open ConnectIQ at; links in emails start with it |
| `ASSIST_PROVIDER` | `off` | `groq`, `ollama` or `off` (see "The assistant") |
| `GROQ_API_KEY` / `GROQ_MODEL` | none / `openai/gpt-oss-120b` | Groq key and model |
| `OLLAMA_BASE_URL` / `OLLAMA_MODEL` | `http://host.docker.internal:11434/v1` / `qwen3:8b` | Local Ollama address and model |
| `TAVILY_API_KEY` | none | Turns on Research |
| `LLM_PRICE_INPUT_PER_MTOK` / `LLM_PRICE_OUTPUT_PER_MTOK` | none | Your model's price per million tokens, for the cost estimate on Analytics |
| `SEARCH_PRICE_PER_CALL` | none | Your search provider's price per search, for the same estimate |
| `ENRICHMENT_PAUSE_SECONDS` | `2.0` | Pause between company research calls, to stay inside a free tier's rate limit |
| `BRIGHTDATA_API_KEY` (or `BRIGHT_DATA_API_KEY`) | none | Turns on public-profile lookup (where people are) through Bright Data |
| `BRIGHTDATA_PRICE_PER_PROFILE` | none | Your Bright Data price per profile, for the cost shown before a lookup |

## Accounts

- **Forgot your password?** on the sign-in page emails a link that works once, for an hour. Using it signs the account out
  everywhere else, including the Chrome extension. The page says the same thing whether or not an address has an account.
- **Confirming an address**: a new account gets a link that works for 3 days, and a reminder above every page until it is
  used. It isn't required unless `REQUIRE_VERIFIED_EMAIL=true`.
- Both need the `SMTP_*` settings and `EMAIL_FROM`. Without them, whoever runs ConnectIQ makes the link and passes it on:
  `docker compose exec api python -m app.account_link reset you@example.com` (or `verify`).
- **Delete account** (Settings, Account) asks for the password, closes the account at once and deletes everything in it in
  the background. It can't be undone. Database backups you made keep their copy.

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
  app/modules/connections  cleaning, built-in rules (rules.py), the rule engine (ruleset.py), filters,
                           results, export, person fixes (overrides.py), companies/changes/charts (insights.py)
  app/modules/rules        the user's own rules and categories, re-classification task
  app/modules/people       saved details per person, contact history, the details import (importer.py)
  app/modules/linkedin     official LinkedIn sign-in, scheduled publishing, what LinkedIn allows
  app/modules/events       live updates for open pages and the extension
  app/modules/extension    pairing the Chrome extension, and what its token can do
  app/modules/founders     founder research: findings with sources, ideas, scores, approaches, the research agent
  app/modules/assist       the optional chat: model client (provider.py), read-only tools (tools.py),
                           web search (search.py), the tool loop and research (service.py), check command
frontend/   React + TypeScript + Ant Design, served by nginx (which also proxies /api)
extension/  the Chrome extension (Manifest V3, TypeScript)
e2e/        browser tests on a throwaway copy of the app, and the speed check
data/       your own exports (git-ignored, never committed)
.github/    CI: tests, builds and a full Docker start on every push
PLAN.md     the single, current project plan
```

## Privacy

- Your CSV is stored only until processing completes, then deleted; the processed rows stay in your
  local database until you delete the upload (or the whole volume).
- Each account sees only its own uploads, results and saved details.
- Saved details (notes, status, contact history) are never sent to the assistant: its tools don't return them.
- Logs never contain names, emails or file contents, and never the text of chat questions or answers.
- The assistant is off unless you turn it on. When on, it sends the data described under "The assistant", never
  emails, and keeps no chat history on the server (the conversation lives in your browser tab).
- Company research sends only company names to the AI provider (and, if you tick "check on the web", one search per
  company name to Tavily). Never people, titles, emails or messages. Its answers stay "inferred" or "unverified"
  until you confirm them; your values always win.
- Profile lookup sends only the LinkedIn profile links you choose to Bright Data, which reads the public pages logged
  out: your own LinkedIn account and cookies are never used. Only the location (country, city) is kept, as
  "unverified" with the profile as its source; nothing else from the page is stored.
- Deleting your account deletes its people, messages, drafts, resumes, imports and connections from the database. Posts
  already on LinkedIn stay there, and so does anything in database backups.
- Emails ConnectIQ sends hold only a one-time link. The database keeps a hash of it, never the link.
- Keep real exports in `data/` (git-ignored). Never commit them.

## Verification status

Phase 10 (opportunities and applications, saved posts and research, resumes, analytics, ranking evaluation) was verified on 20 December 2026: 408 backend tests (the 393 earlier ones unchanged, plus 15 new), ruff and mypy clean, 24 frontend tests and the build; migration 0009 on the live database after a backup (5,932 contacts unchanged, `alembic check` reports no drift); a browser run with the throwaway account (add an application, applied date moves it to Applied, overdue next action shown, interview stage moves it to Interviewing, a resume version linked and counted on Career, a saved post added, the dashboard cards and Analytics showing those records, a "worth contacting" judgment counted in suggestion quality). Fixed during that run: pressing Enter in a date field saved the form half filled, an applied date left the status at Saved, the weekly chart labelled its axis 0.25, and the AI cost note contradicted the figure next to it. The archive's career files were checked against your real archive by counts only (22 applications, 25 saved jobs, 588 saved posts); they have not been imported into your account. See PLAN.md, section 21.

Phase 9 (outreach CRM, approval-bound drafts, follow-ups) was verified on 19 December 2026: 393 backend tests (the 382 earlier ones unchanged, plus 11 new), ruff and mypy clean, 24 frontend tests and the build; migration 0008 on the live database (5,932 contacts unchanged, no schema drift); a browser run with the throwaway account (start outreach from Daily Priorities, edit and approve the draft, mark it sent, follow-up scheduled 5 days out, shown on Follow-ups, the dashboard and the contact page). Two bugs found in that run were fixed: an edited template draft reopened in edit mode so it could not be approved, and the contact page showed "no outreach" while loading. See PLAN.md, section 20.

Phase 8 (daily objectives, explainable objective-specific scoring) was verified on 19 December 2026: 382 backend tests
(the 348 earlier ones unchanged, plus 34 new), ruff and mypy clean, 24 frontend tests and the build; migration 0007 on
the live database (no existing row changed, no schema drift); every objective scored on a throwaway copy of the real
contacts (0.3 to 4 s per first run, unchanged contacts skipped on reruns), and a browser run with the throwaway account
(set an objective, rank, explanation, contact page scores). See PLAN.md, section 19.

Phase 7 (LinkedIn archive import, review queue, message history) was verified on 19 December 2026: 348 backend tests
(the 323 earlier ones unchanged, plus 25 new), ruff and mypy clean, 23 frontend tests and the build; migration 0006 on
the live database (no existing row changed); the real archive applied to a throwaway copy of the database (417 people
linked by profile URL, 90 to review, re-applying changes nothing), and a browser run with a synthetic archive and the
throwaway account (preview, apply, link, add, contact page, dashboard). See PLAN.md, section 18.

Phase 6 (one record per person and company, provenance, audit, sidebar) was verified on 19 December 2026: 323 backend
tests (the 308 earlier ones unchanged, plus 15 new), ruff and mypy clean, 23 frontend tests and the build; migration 0005
on the live database (5,928 contacts, 3,910 companies) and a browser run with a synthetic file and a throwaway account
(import, dashboard, set / undo a value, companies). See PLAN.md, section 17.

Phase 5 (saved details, contact history, the import) was verified on 19 December 2026: 308 backend tests, 19 frontend
tests, lint, strict type checks and the build, and a browser run of the whole flow with synthetic files (save details,
log a contact, import, filter, then a newer export that carries everything over). See PLAN.md, section 16.

Verified earlier in the build environment: 289 backend tests (unit and integration, real PostgreSQL and Redis), lint and
strict type checks on Python 3.12 and 3.13; 18 frontend unit tests and the strict build; the real LinkedIn export
processed end to end in a browser through the API, a Celery worker, Redis, PostgreSQL and this repository's nginx
configuration, including every Phase 2, 3 and 4 feature (details in [PLAN.md](PLAN.md), section 12).

Not verified: real calls to Groq and Tavily. The build environment can't reach them, so the Chat tab was tested
against a local stand-in server speaking the same protocol. Run the check command above once with your keys.

Docker images couldn't be pulled in that environment; they were built and run on the owner's machine, and the CI
`docker` job builds and starts the whole stack on every push. If anything fails, `docker compose logs api worker`
says why.

**Updating an existing install:** `docker compose up --build` applies the new database migration automatically
(the `migrate` service). Results you processed before are re-classified with the current rules the first time you
open them; nothing has to be uploaded again.
