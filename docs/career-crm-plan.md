# ConnectIQ → Career CRM: audit and architecture proposal

**Product definition.** ConnectIQ is a LinkedIn-focused career intelligence and relationship management platform
that helps users understand their LinkedIn network, discover opportunities, prioritize valuable connections, manage
conversations, and build meaningful professional relationships.

Status: **Phase 6 built and verified, 19 December 2026** (PLAN.md, section 17). Phases 7 to 10 are proposals, not built. Once approved, the agreed
parts move into PLAN.md (the single project plan) and are built phase by phase on `feature/career-crm`.

---

## Part A. Audit of the current application

### A1. What exists (commit `5a3230f`, `main`)

| Area | What is there | Quality |
| --- | --- | --- |
| Stack | FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 16, Celery + Redis, React 18 + TypeScript + Ant Design + TanStack Query, nginx, Docker Compose | Modern, pinned, no unnecessary infrastructure |
| Structure | Modular monolith: `app/modules/{auth,uploads,jobs,connections,rules,people,assist}`, each with models, schemas, repository/service and a thin router | Good: matches the target style already |
| Import | Upload a connections CSV → validate → background processing → results. Duplicate files are recognized, problems are reported per row, and processing is idempotent and can be retried | Solid |
| Classification | Deterministic categories and seniority (versioned rules), your own rules and categories, per-person fixes, automatic re-classification | Solid, explainable, tested |
| Insights | Companies grouped by normalized name, changes between two exports, charts | Good, but tied to one upload at a time |
| Saved details (Phase 5) | Status (7 values), score, country, location, tags, notes, next follow-up, contact history, additive CSV import, carried over to newer exports | Useful, but flat: one score, one status, no message content |
| LLM | Optional chat over results with read-only tools; Research on one person (Tavily + Groq), with careful same-name filtering | Careful design; free-text only, no usage tracking |
| Security | argon2id, hashed session tokens, SameSite cookies plus a CSRF header, owner-scoped SQL (404 for other users' records), body limits, scrubbed JSON logs, formula-safe CSV export | Good |
| Tests | Per PLAN.md: 308 backend tests (unit and integration on real Postgres and Redis), 19 frontend tests, ruff, `mypy --strict`, CI on every push | Good. **Not re-run in this session** |

Live database right now: 1 user, 1 processed job, 5,928 connections, 0 saved people, 0 contact events, 0 rules.
Migration head `0004`.

### A2. Keep as is

Auth and sessions; the upload validator and CSV reader; the processing pipeline pattern (claim → process → single
transaction finish); the classification engine, your rules, categories and per-person fixes; company-name
normalization (`company_key`); the error envelope, logging, pagination, ownership helpers and health checks; the
Research matching logic (`assist/matching.py`); the test infrastructure and CI; Docker Compose.

### A3. Technical debt and architectural risks

| # | Finding | Why it matters for the CRM |
| --- | --- | --- |
| R1 | **No canonical contact.** `connections` holds one row per person *per upload*. Saved details hang off a text key (`people.profile_key`) with no foreign key. Every API route is scoped to one upload (`/jobs/{id}/connections/...`). | A CRM needs one record per person that outreach, scores, emails and opportunities can point to. This is the main structural change. |
| R2 | **No companies table.** A company is only a text column per row, plus a derived `company_key`. | Company intelligence (website, headquarters, industry, size, careers page) needs one reusable record per company. |
| R3 | **Flat saved details.** One `score`, one `status` (a CHECK constraint with 7 values), and `country` has no source or confidence. | Conflicts with objective-specific scores, the 14-status workflow and "never overwrite verified data". |
| R4 | **Contact history has no content.** `contact_events` stores date, channel, direction and a summary only. | The outreach CRM needs full messages, purposes, drafts and approvals. |
| R5 | **No provenance or audit trail.** PLAN.md deliberately left out audit tables. | Required now: enrichment evidence, manual overrides, the history of sensitive changes. |
| R6 | **The LLM client is chat-only.** No structured output, no validation, no cache, no token or cost tracking. | The staged enrichment and scoring pipeline needs all four. |
| R7 | **The frontend is a single page with tabs.** No router and no URL state; `ResultsPanel.tsx` is 457 lines. | The sidebar navigation with detail pages needs a router and a page/component split. |
| R8 | **Imports are limited to Connections.csv.** Your full LinkedIn archive is unused. | See A4: it holds your message history, invitations, saved posts and job applications. |
| R9 | **Scope statement.** PLAN.md lists dashboards, enrichment and LLM work as out of scope. | That needs an explicit update when this plan is approved. |

### A4. Data you already have (checked on this machine, counts only, no content read)

`Downloads\Complete_LinkedInDataExport_12-01-2026.zip.zip` is a **full** LinkedIn archive, not only connections:

| File | Rows | Use in the CRM |
| --- | --- | --- |
| `Connections.csv` | 5,928 people | Byte-identical to `data/Connections.csv` (checked by SHA-256); the base contact list |
| `messages.csv` | 1,466 messages, 501 conversations | Relationship history: **416 of your connections** appear in it, matched by profile URL (18 other URLs belong to non-connections) |
| `Invitations.csv` | 2,894 | Who invited whom, with the invitation note: first-touch history |
| `Saved_Items.csv` | 588 | Saved posts (URL + date) |
| `Jobs/Job Applications.csv` | 22 | Opportunities you already applied to (company, title, job URL, resume name) |
| `Jobs/Saved Jobs.csv` | 25 | Opportunities you saved |
| `Company Follows.csv` | 499 | Companies you care about: a scoring signal |
| `Profile.csv`, `Positions.csv`, `Skills.csv`, `Job Seeker Preferences.csv` | 1 / 3 / 66 / 1 | Your own profile: defaults for objectives and the Career & Resume page |

The messages file carries profile URLs for sender and recipients, so matching is mostly exact. Ambiguous cases do
exist: group conversations, people who changed their URL, and senders shown by name only. They go to a review queue
and are never guessed.

### A5. What can and cannot be filled honestly

| Field | Realistic source | Coverage you can expect |
| --- | --- | --- |
| Relationship history, last contact, reply behaviour | messages.csv + Invitations.csv | Exact for the 416 matched connections |
| Company website, industry, size, headquarters, careers page | Web search (Tavily, free tier) + LLM extraction with cited evidence; Wikidata for larger firms; manual entry | Good for real companies, done in priority order. Not all ~3,900 at once |
| Person's country or city | (1) location words already in the title text, stored as *inferred*, low confidence; (2) Research on one person; (3) a fast manual **verification queue** that opens the LinkedIn profile in your browser so you type the country | Partial by design. Unknown stays marked unknown |
| Email | 190 in the export; Research results; company contact pages; manual entry; an *optional* provider (for example Hunter's free tier) behind an interface, off by default | Low, and that is the honest answer. Guessed address patterns are **not** generated in this plan |
| Hiring and remote-hiring signals | Careers page and job-posting search per company, prioritized by your objective | Per company, cached |

Not done, as you specified: scraping LinkedIn, using your LinkedIn cookies, or automated visits to profiles. The
verification queue only opens a profile in your own browser; you read it, and you type what you saw.

---

## Part B. Target architecture

### B1. Shape

The same modular monolith and the same containers. **No new services.** New backend modules sit next to the existing
ones:

```text
app/modules/
  auth, uploads, jobs, rules            (kept)
  connections                           (kept: per-import rows = the original imported data)
  contacts        NEW  canonical person, resolved fields, detail view
  companies       NEW  canonical company, linked contacts
  imports         NEW  LinkedIn archive (ZIP) import: preview, validation, idempotent apply
  intelligence    NEW  facts with provenance, evidence, enrichment pipeline, verification queue
  llm             NEW  one gateway: structured output, Pydantic validation, cache, rate limits, usage and cost
  objectives      NEW  daily objectives, scoring models, contact scores with explanations
  outreach        NEW  outreach records, messages, drafts, approvals
  followups       NEW  follow-up engine and tasks
  emails          NEW  email addresses with source and verification
  opportunities   NEW  opportunities linked to contacts and companies
  research        NEW  saved posts and research records
  career          NEW  resume versions, your own profile
  analytics       NEW  dashboard metrics from real records
  audit           NEW  audit log written by services, never by routers
  assist          (kept; moved onto the llm gateway)
  people          (kept for one release for compatibility, then retired; its data moves into contacts/outreach)
```

Layering rule, already used in the code and now enforced for every module: router (HTTP only) → service (business
rules, transactions, audit) → repository (owner-scoped SQL) → models. Integrations (Tavily, LLM, optional email
provider) sit behind small interfaces in `llm/` and `intelligence/providers/`, with fakes for tests.

### B2. The three ideas the design rests on

**1. Original, enriched and manual data stay separate.**

- *Original*: the `connections` rows of each import batch. They are never edited; each new export adds a batch.
- *Facts*: every enriched or manual value is a row in `contact_facts` or `company_facts`. Each row has a field, a
  value, a source (import, inferred, research, llm, manual, provider), a confidence, a status (unverified, verified,
  rejected), a link to evidence, `created_at`, and `superseded_at`.
- *Resolved*: `contacts` and `companies` hold the current best value of each field, recomputed by one function with
  fixed precedence: **manual or verified > newest import > inferred or LLM, by confidence**. An inferred value can
  never replace a manual or verified one. A conflict is recorded as an unverified fact and shown for review.

**2. A score belongs to an objective and a model version, never to the person.**

- `scoring_models` (objective key + version) holds weights as data. A version is never edited once used; changing
  weights creates a new version.
- `contact_scores` holds contact, model version, score, confidence, signals in favour and against (with weights),
  missing information, recommended action, the hash of the inputs, and `computed_at`. Old rows are kept, which
  makes the history auditable.
- The engine is deterministic Python. An LLM assessment is just **one** optional signal with a capped weight, read
  from a cached and validated assessment. Your verification overrides any signal it contradicts. The same inputs
  under the same model version always give the same score.
- Scoring all 5,928 contacts deterministically takes milliseconds of CPU, so ranking needs no LLM. LLM work is
  limited to the top candidates of the current objective, on request.

**3. Nothing leaves without your approval of that exact message to that exact person.**

- An outreach message has the states draft → awaiting approval → approved → sent → received.
- An approval stores the contact id and a hash of the message text. Editing the text voids the approval, and an
  approval cannot be reused for another message.
- ConnectIQ **never sends anything**. "Sent" means you sent it yourself (LinkedIn, email) and marked it in
  ConnectIQ. Sending could become an integration later, behind the same approval gate.

### B3. Database schema (new tables; existing tables kept)

All owned tables carry `owner_id` (FK users, cascade), UUIDv7 `id`, `created_at` and `updated_at`, and are
queried owner-scoped, as today.

| Table | Key columns | Constraints and indexes |
| --- | --- | --- |
| `import_batches` | kind (connections, messages, invitations, saved_items, job_applications, saved_jobs, company_follows), source_upload_id, source_file, status, counts JSON, preview JSON, applied_at | unique (owner, kind, sha256): idempotent |
| `contacts` | profile_key, profile_url, first/last/full name, current_company_id → companies, position, seniority, categories, country, city, primary_email_id, relationship_stage, first_connected_on, last_seen_batch_id, in_latest_export, last_contacted_on, last_reply_on, enrichment_status, verification_status | unique (owner, profile_key); trigram search; GIN on categories; indexes on country, relationship_stage |
| `connections` (existing) | + `contact_id` FK, + `import_batch_id` | backfilled; stays the original row |
| `companies` | company_key, name, website, domain, hq_country, industry, size_band, description, careers_url, remote_signal, hiring_signal, last_verified_at | unique (owner, company_key); index on domain |
| `contact_facts` / `company_facts` | subject id, field, value JSONB, source, confidence 0–1, status, evidence_id, actor (user or system), superseded_at | index (subject, field) where not superseded |
| `evidence` | kind (url, message, import_row, llm_output, manual_note), url, excerpt (short), retrieved_at, content_hash, llm_call_id | |
| `llm_calls` | purpose, provider, model, prompt_version, input_hash, output JSON, valid, tokens in/out, est_cost, latency_ms, error_code | unique (owner, purpose, prompt_version, input_hash) where valid: the cache |
| `daily_objectives` | for_date, primary, secondary, countries[], regions[], work_arrangement, company_types[], industries[], extra_filters JSON, scoring_model_id | unique (owner, for_date) |
| `scoring_models` | objective_key, version, weights JSON, description, is_builtin | unique (owner, objective_key, version) |
| `contact_scores` | contact_id, scoring_model_id, objective_id, score 0–100, confidence, signals JSON, missing JSON, recommended_action, inputs_hash, computed_at | index (owner, scoring_model_id, score desc); latest per contact and model |
| `outreach_records` | contact_id, purpose, channel, status (14 values), opportunity_id, started_on, last_message_at, last_response_at, next_follow_up_on, follow_up_count, notes | index (owner, status), (owner, next_follow_up_on) |
| `outreach_messages` | outreach_record_id, direction, channel, body, occurred_at, state, approved_at, approved_hash, source (manual, messages_import, invitations_import), source_ref | unique (owner, source, source_ref): re-imports never duplicate |
| `follow_up_tasks` | outreach_record_id, due_on, reason, state (open, done, skipped, cancelled), rule_applied, overridden_by_user | index (owner, state, due_on) |
| `email_addresses` | contact_id, address (lower-cased), kind (professional, personal, unknown), source, status (unverified, verified, bounced, rejected), verified_at, evidence_id | unique (owner, contact_id, address) |
| `opportunities` | title, kind (full_time, part_time, contract, freelance, consulting, collaboration, referral, other), company_id, contact_id, country, work_arrangement, source_url, status, discovered_on, deadline, resume_version_id, next_action, notes | index (owner, status) |
| `opportunity_contacts` | opportunity_id, contact_id, role | many contacts per opportunity |
| `saved_posts` / `research_records` | source_url, summary, notes, posted_on, saved_on; links to contacts, companies, opportunities and outreach through small link tables | |
| `resume_versions` | name, file reference or text, notes, created_on | |
| `match_reviews` | import_batch_id, source_ref, reason (ambiguous, unmatched, group_conversation), candidates JSON, resolution, resolved_contact_id | the manual review queue |
| `saved_views` | page, name, filters JSON, sort | |
| `audit_logs` | actor, action, entity, entity_id, before JSON, after JSON, request_id, at | append-only; index (owner, entity, entity_id) |

Statuses (the 14 you listed) live in Python constants plus a CHECK constraint, the same pattern as today. Adding
one later is a one-line migration.

### B4. Migration strategy (backward compatible)

1. Migration `0005` creates `contacts`, `companies` and `import_batches`, and adds `contact_id` and
   `import_batch_id` to `connections`. A backfill makes one contact per (owner, profile_key) from the newest row and
   one company per (owner, company_key), and links them. About 5,928 contacts and about 3,900 companies: seconds.
2. `0006` and later add the remaining tables per phase. Existing `people` and `contact_events` rows are copied into
   contact facts, outreach records and messages; there are 0 such rows today, but the copy is written and tested
   anyway.
3. The existing `/jobs/{id}/...` endpoints keep working until the new pages replace them. They are removed only in a
   later cleanup phase, after their tests have been ported.
4. Every migration has a tested downgrade, as `0002`–`0004` do today.
5. Importing a newer export adds a batch, refreshes original fields on the contact through the precedence rule, and
   never touches manual or verified facts, outreach, scores or notes. Re-importing the same file changes nothing.

### B5. Enrichment pipeline (cost-conscious)

```text
Stage 0  deterministic   categories, seniority, location words in the title, company_key      (all contacts, free)
Stage 1  company first   website/HQ/industry/size/careers, one company serves all its people (priority order)
Stage 2  prioritize      score contacts for today's objective; take the top N with missing key facts
Stage 3  person research Research (existing matcher) for those N only; evidence stored, facts unverified
Stage 4  LLM extraction  only where text needs interpreting; JSON validated by Pydantic; cached by input hash
Stage 5  you verify      verification queue; verified facts win forever
```

Celery tasks with per-provider rate limits (Redis), bounded retries with backoff, and a daily budget (calls and
estimated cost) per provider; when the budget is reached, tasks stop with a clear status rather than failing
silently. Re-analysis happens only when the input hash changes or you ask for it. Usage and cost are shown on the
dashboard.

### B6. Follow-up rules (defaults; editable)

| Event | Rule |
| --- | --- |
| Marked contacted | First follow-up due after 5 business days |
| No reply after the first follow-up | Second follow-up after 7 business days, then stop (maximum 2) |
| Reply received | Open follow-ups cancelled; the record moves to Replied |
| Not interested / Do not contact / Closed | No follow-ups; open ones cancelled |
| Meeting scheduled | A reminder the day before, if a date is set |
| Manual date | Always wins; marked as overridden |

Due and overdue items are computed from `follow_up_tasks`, so no scheduler is needed. A daily reminder (Celery beat
or an email digest) is optional and can come later.

### B7. Frontend

React Router with an app shell (Ant Design `Layout.Sider` + `Menu`), with the URL holding the page, filters and
selection, so views can be bookmarked and saved. Pages: Dashboard, Daily Priorities, Connections (list + contact
detail), Companies (list + detail), Opportunities, Outreach CRM, Follow-ups, Saved Posts, Career & Resume, Analytics,
Settings (rules and categories, scoring weights, providers and budgets, imports). Existing tabs move to their pages:
Overview → Analytics, Companies → Companies, Changes → Imports, Rules → Settings, Chat → a drawer available
everywhere. Shared pieces (filter bar, data table with server paging, status tags, evidence popover, empty, error and
loading states) become components. The layout is responsive: the sider collapses, and tables become cards on narrow
screens.

---

## Part C. Phases

Each phase ends with: migrations up and down tested, new tests, the **full existing suite green**, ruff and
`mypy --strict`, frontend typecheck, tests and build, the Docker stack started, and the workflow walked through in
the browser. Each phase is reported with what was verified and what was not. A UI on its own never counts as done.

| Phase | Purpose | Acceptance criteria (abridged) |
| --- | --- | --- |
| **6. Foundation** | Canonical contacts and companies, import batches, audit log, app shell with sidebar and router; existing features moved onto pages unchanged | Backfill gives 5,928 contacts and one company per key on the live data; contact detail page shows original rows from every batch; all 308 existing tests pass; old endpoints still work |
| **7. LinkedIn archive import** | Upload the full ZIP; preview (new, existing, updated fields, duplicates, unmatched, missing); apply connections, messages and invitations; review queue for ambiguous matches | On your archive: 416 connections get their message history; re-applying changes nothing; ambiguous items appear in review, never guessed; preview counts equal an independent count |
| **8. Outreach CRM + Follow-ups** | Outreach records and messages, 14 statuses, drafts and per-message approval, follow-up engine, Outreach and Follow-ups pages | Approval is bound to the person and the hash of the text (tests prove editing voids it, reuse is refused); follow-up rules B6 tested on dates; a reply cancels follow-ups |
| **9. Companies + facts and evidence** | Company pages, facts with provenance and the precedence rule, evidence viewer, verification queue, manual overrides, audit trail | Inferred values never overwrite manual ones (tested); each value shows its source and confidence; Company Follows imported as a signal |
| **10. LLM gateway + staged enrichment** | Structured, validated, cached LLM calls; usage and cost; budgets; company enrichment and person research in priority order | A repeated call hits the cache (no tokens used); invalid JSON is rejected and stored as invalid; budget stop tested; fake providers in tests, one live check command |
| **11. Daily objectives + scoring** | Objectives page, built-in objective models (the 11 you listed), versioned weights, explanations, scores history | Same inputs give the same score; every score lists signals, missing data, confidence and an action; changing weights creates a new version, and old scores remain readable |
| **12. Emails** | Multiple addresses per contact, source, type and verification; missing-email queue ranked by objective; provider interface (off by default) | 190 existing emails imported as "from LinkedIn export"; nothing guessed; manual correction is audited |
| **13. Opportunities, saved posts, research, resume** | Modules and pages; import Saved Jobs, Job Applications and Saved Items; link to contacts, companies and outreach | 22 applications + 25 saved jobs + 588 saved items imported idempotently; links work both ways |
| **14. Dashboard + Analytics** | Network, outreach, opportunity and research metrics with date, objective, country and status filters; LLM usage | Every number is tested against a SQL count on seeded data; nothing is hardcoded |
| **15. Cleanup** | Retire `/jobs/{id}/...` routes and `people`, update README and PLAN.md | Old tests ported; no dead code |

Phases 6 and 7 bring the biggest gain soonest: one contact list with your real conversation history, before any
LLM spend.

---

## Part E. Phase 6 detailed design (canonical CRM foundation)

Directive of 19 December 2026: build Phase 6 alone, then report back before Phase 7. The scope is the data
architecture first, with plain screens and no UI polish.

### E1. How canonical contacts connect to what exists

```text
import_batches 1───1 processing_jobs (job_id, SET NULL on upload delete: the history stays)
      │
connections (original rows, never edited) ──contact_id──▶ contacts ◀──contact_id── people (saved details, Phase 5)
      │                                              │   ▲                └──contact_id── contact_events
      └─company_key ──▶ companies ◀──company_id──────┘   │
                                                     contact_facts ──▶ evidence
audit_logs (append-only, every sensitive change)
```

- **One contact per (owner, normalized profile URL).** It is created when the first import that contains the
  person finishes, inside the same transaction that writes the rows. A newer export reuses the contact; it never
  makes a second one.
- **Rows without a profile URL** do not create a contact. They stay import rows with `contact_id` NULL, and are
  counted as "unlinked" on the dashboard. Phase 7's review queue resolves them. Names are never used to merge.
- **Identity fields** (names, URL) are copied to the contact from the newest import that contains the person. If
  that upload is deleted, the contact points at the next newest one. If no import remains, the contact keeps its last
  known values: deleting a file never deletes a person.
- **Categories and seniority** stay on the import rows, which remain the single source the rules engine maintains.
  The contact reads them from its newest row (`latest_connection_id`), so rules, fixes and re-classification keep
  working unchanged.
- **Companies:** one per (owner, `company_key`). Its display name is the most common spelling.
  `contacts.company_id` follows the resolved company field.
- **Phase 5 data:** `people` and `contact_events` gain a `contact_id` foreign key, backfilled from the profile key.
  The Phase 5 endpoints keep working. Country and location saved through them are also written as facts, so the
  contact shows them with provenance.

### E2. Provenance: facts and resolution

`contact_facts` holds each value someone or something asserted about a contact field. It records field, value,
source (`import`, `manual`, `inference`, `research`, `llm`, `provider`, `archive`), status, confidence, evidence,
actor, when it was observed, and when it was superseded.

Fields in Phase 6: `position`, `company`, `email`, `country`, `city`. The newest import row counts as an implicit
`import` / `unverified` candidate, so imported values are never copied into facts twice.

Resolution per field (one function, `contacts/resolve.py`), highest first:

| Tier | Fact status | Typical source |
| --- | --- | --- |
| 4 | `manually_verified` | You entered or confirmed it |
| 3 | `verified` | Confirmed by evidence (Research with a matching source) |
| 2 | `unverified` | The latest import; an unconfirmed research finding |
| 1 | `inferred` | Rules or an LLM guess (never above tier 1) |

The field's state is one of the six statuses: `manually_verified`, `verified`, `unverified`, `inferred`,
`unknown` (no value from any source, or explicitly marked unknown) or `conflicting`. It is `conflicting` when a
**newer** tier-2+ value disagrees with the winning value. The winning value is still shown, the candidates are
listed, and nothing is overwritten until you choose. Choosing one writes a `manually_verified` fact, and the
conflict ends. "Undo my change" supersedes your facts for that field, and the field falls back to the next tier. An
LLM confidence never raises a fact's tier.

### E3. Migration `0005` (with a tested downgrade)

1. Create `companies`, `contacts`, `import_batches`, `evidence`, `contact_facts` and `audit_logs`.
2. Add `connections.contact_id` (FK, SET NULL), `people.contact_id` and `contact_events.contact_id` (FK, CASCADE,
   NOT NULL after the backfill).
3. Backfill in SQL:
   - one import batch per completed job;
   - companies from the distinct `company_key` values;
   - contacts from every profile key in connections, people and contact events (people known only from a
     details import get a contact with a URL and no name);
   - the newest row per contact (by job finish time);
   - the links on connections, people and events;
   - saved country and location become `manual` / `unverified` facts. Conservative: Phase 5 cannot tell typed values
     from imported ones.
4. Downgrade drops the new columns and tables. The data of `0004` is untouched either way.

On the live database (5,928 rows, about 3,900 company keys) this runs in seconds.

### E4. Exact files

| Kind | Files |
| --- | --- |
| New backend module | `app/modules/contacts/{models,schemas,sync,resolve,service,router}.py` (contacts, companies, import batches, facts, evidence) |
| New backend module | `app/modules/audit/{models,service}.py` |
| New backend module | `app/modules/dashboard/{service,router}.py` |
| Changed | `app/db/models.py` (register models), `app/main.py` (routers), `jobs/pipeline.py` (sync contacts in `_finish`), `uploads/service.py` (re-point contacts after a delete), `people/{models,service,importer}.py` (contact_id, facts for country/location), `connections/schemas.py` (`contact_id` on result rows) |
| Migration | `migrations/versions/0005_canonical_contacts.py` |
| Tests | `tests/integration/test_contacts_sync.py`, `test_provenance.py`, `test_contacts_api.py`, `test_dashboard.py`, `test_migrations.py` (0005), `conftest.py` (new tables) |
| Frontend | `react-router-dom`; `src/app/AppShell.tsx` (sidebar), `src/features/{dashboard,contacts,companies}/…`, placeholder pages for later phases; the current workspace moves unchanged to Settings → Imports |

### E5. API added (existing endpoints unchanged)

| Method and path | Purpose |
| --- | --- |
| `GET /api/v1/contacts` | Canonical contacts: search, categories, seniority, company, country, has email, missing field, field status; sort; paging |
| `GET /api/v1/contacts/{id}` | Detail: resolved fields with status, source and candidates; company; every import row across batches; facts history; saved details and contact history; audit entries |
| `POST /api/v1/contacts/{id}/facts` | Record a manual value (or "unknown") for a field, with an optional note or source URL |
| `POST /api/v1/contacts/{id}/facts/{fact_id}/confirm` | Confirm a candidate: it becomes `manually_verified` |
| `DELETE /api/v1/contacts/{id}/fields/{field}` | Undo your values for a field; it falls back to the next tier |
| `GET /api/v1/companies`, `GET /api/v1/companies/{id}` | Companies with contact counts; one company and its contacts |
| `GET /api/v1/import-batches` | Import history |
| `GET /api/v1/dashboard` | Counts from the database only (contacts, new in latest import, unlinked rows, emails, field statuses, companies, saved details, follow-ups due, contacts logged) |

### E6. How tests and security are preserved

The full existing suite runs unchanged after every step, and any failure blocks the phase. New routes use the same
`current_user` dependency, owner-filtered SQL (other users' records answer 404), the CSRF header, the error envelope
and the unit-of-work middleware. Audit rows hold the before and after values in your own database, because that
is their purpose. Application logs still never contain names, e-mails or values.

---

## Part D. Decisions needed from you

1. **Archive.** Use `Complete_LinkedInDataExport_12-01-2026.zip.zip` (Downloads) as the "existing export", including
   messages and invitations? (Its Connections.csv is the same file as `data/Connections.csv`.) I would copy it into
   the git-ignored `data/` folder.
2. **Providers.** Keep Groq (LLM) and Tavily (search) free tiers as the defaults, with no paid service required? Any
   optional email provider to support (for example Hunter, free 25 lookups a month), or none for now?
3. **Country.** Accept that a person's country comes from inference (low confidence), Research, and your manual
   verification queue, with no automated profile visits?
4. **Scope of this branch.** Start with Phase 6 now and report back before Phase 7, or run 6 and 7 together?
