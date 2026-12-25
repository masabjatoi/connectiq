# LinkedIn workspace: final report (24 December 2026)

Branch `feature/linkedin-workspace`, not committed. Deployed to the local ConnectIQ only.
**No real LinkedIn account has been contacted.** Everything about LinkedIn was tested against a stand-in that follows
its published API; a real connection needs a LinkedIn developer app that only the owner can create
([linkedin-setup.md](linkedin-setup.md)).

## 1. What was there
One FastAPI backend split by domain, one database, a Celery worker, a React frontend, 20 modules of working features.
Content Studio could plan and approve posts, but publishing was by hand. Nothing updated without a reload, there was no
extension, no browser tests, no frontend linting, and the frontend only worked on the API's own address.

## 2. What it is now
Three parts that build, test and configure separately: `backend/`, `frontend/`, `extension/`, plus `e2e/`.
The backend stays one application on purpose. See [architecture.md](architecture.md).

## 3. Frontend
Integrations page (LinkedIn, extension, publication history), Publish tab on each post, live updates and notices,
configurable API address, one live connection shared by all open tabs, ESLint and a formatting check on the new files. Unsaved text in a post is no longer replaced
when the post changes elsewhere.

## 4. Backend
LinkedIn sign-in with encrypted tokens, what LinkedIn allows, scheduling, publishing at most once with safe retries,
event log with a live stream, extension pairing with limited tokens, and a separate publisher process.

## 5. Extension
Manifest V3, no content scripts, no LinkedIn access. Pairing by typed code, person lookup, notes, saved links,
notifications, and clear disconnected, expired and unreachable states. Install: [extension/README.md](../extension/README.md).

## 6. Database
Migration 0014 adds five tables and changes none. Applied to the live database after a backup, with the same number of
people, values, messages, posts and activities before and after.

## 7. API
`/api/docs` lists every operation. New: `/integrations/linkedin…`, `/publications…`, `/content/posts/{id}/publications`,
`/events`, `/events/stream`, `/extension/…`. No existing address changed.

## 8. Security
- Tokens encrypted at rest; extension tokens and codes stored as hashes; none logged.
- Approving a pairing needs the code typed in ConnectIQ, five tries, ten minutes.
- An extension token can't reach the web app's API; every record is checked against its owner.
- CORS is off unless addresses are listed, and `*` is refused.
- `pip-audit` and `npm audit` (frontend, extension, e2e): no known vulnerabilities. No keys found in changed files.
- This was a review by the author with tests, not an independent penetration test.

## 9. LinkedIn: what needs approval, and what isn't available
| Feature | State |
|---|---|
| Sign in, publish and schedule your own text posts | Built; needs your developer app (self-serve) |
| Publish as a company page | Not built; needs the Community Management API, reviewed by LinkedIn |
| Likes and comments on your posts | Not possible; `r_member_social` is for approved partners |
| Read connections, read or send messages | Not possible; no API. Imports, manual logging and sending by yourself instead |

There is no scraping, page reading, cookie use or automation of LinkedIn in this work.

## 10. Speed (7,000 people, local computer, 20 calls each)
Import 22 s. Slowest pages: Companies 335 ms typical, 660 ms slowest 5%; Today 117 / 174 ms; People 46 / 68 ms. The rest
stay under 110 ms. Limit in `e2e/perf.mjs`: 1 second. Not a load test with many users at once.

## 11. Tests
| Suite | Total | Passed | Failed | Skipped |
|---|---|---|---|---|
| Backend (real PostgreSQL and Redis) | 613 | 613 | 0 | 0 |
| Frontend unit | 41 | 41 | 0 | 0 |
| Extension unit | 18 | 18 | 0 | 0 |
| Browser, end to end (app 6, publishing 4, extension 3, many tabs 1) | 14 | 14 | 0 | 0 |

Before this branch's work the backend suite was 570 passed. Ruff, mypy (strict), TypeScript and ESLint report no errors.

Two notes on how these ran. After the full backend run, the live update stream gained one option; the 66 tests in the five
files around it were run again and pass. The many-tabs test then failed now and then on a
fully loaded computer. That turned out to be a real bug: a change that arrived during a page's first load was never shown.
It is fixed in `frontend/src/lib/refresh.ts`, with tests that fail without the fix.

Bugs the tests found in the new code, all fixed: a cut connection could have sent a post twice; live updates could be
missed when two changes were saved at once; and with six ConnectIQ tabs open, a seventh never loaded.

Of the 17 workflows asked for, end-to-end browser tests cover login, dashboard, import, duplicates, filtering,
companies, post creation, editing, publishing status, conversation recording, a task for a person, notices,
LinkedIn disconnection and error recovery. Scheduling for a later time is set through the API in the browser test and its
timing is covered by backend tests. Covered by backend tests only: AI research. There is no form for adding one person
by hand; people come from imports.

## 12. Known issues
- Never run against the real LinkedIn.
- LinkedIn access lasts 60 days without automatic renewal, so you reconnect about every two months.
- If a scheduled moment passes while the computer is off or asleep, the post goes out when it is back on.

## 13. Not built, and debt
- **Images and documents in posts, hashtag suggestions, a LinkedIn-style preview.** Posts are text only.
- Component, hook and accessibility tests for the frontend: only logic and whole-app tests exist.
- Metrics, error tracking and failure alerts outside the app: only logs, health checks and in-app notices.
- 59 older frontend files aren't in Prettier's format; reformatting them would bury real changes. Six older
  hook-dependency warnings remain.
- `nginx:1.27-alpine` is an old image and should be updated.

## 14. Deploying
[runbook.md](runbook.md): deploy, check, roll back, fix common problems.

## 15. Next
1. Create the LinkedIn app and publish one real test post.
2. Images in posts.
3. Failure alerts by email, once ConnectIQ runs somewhere other than this computer.
