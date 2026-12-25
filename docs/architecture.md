# Architecture

Three separately built parts that meet only at the documented HTTP API (`/api/docs`, `/api/openapi.json`).

| Part | Built with | Own config | Start alone |
|---|---|---|---|
| `backend/` | FastAPI, SQLAlchemy, Celery, PostgreSQL, Redis | `.env` | `uvicorn app.main:app` |
| `frontend/` | React, Ant Design, Vite | `VITE_API_BASE_URL` at build time (empty: same address) | `npm run dev` |
| `extension/` | TypeScript, Manifest V3 | `CONNECTIQ_SERVER` at build time, or its settings page | `npm run build`, load `dist` |

To host the frontend apart from the API: set `VITE_API_BASE_URL`, list the frontend's address in `CORS_ORIGINS`, and
add the API's address to `connect-src` in `frontend/nginx.conf`. Both must share a parent domain, because the session
cookie is SameSite.

## Processes

- **api** answers requests and streams live updates (`GET /api/v1/events/stream`).
- **worker** runs imports, research and lookups.
- **publisher** is the clock and the LinkedIn queue, apart from the worker so a long job never delays a post.
- **migrate** applies migrations and exits. **web** is nginx with the built frontend.

## Decisions

1. **One backend, split by domain module, no microservices.** One person's CRM has one database and one deployment;
   a network between modules would add failures and no benefit. The publisher is a separate process, not a service.
2. **A post is sent at most once.** Only a failure known to have happened before sending (no connection, 429) is
   retried. If LinkedIn might have received the post, it stops at "needs check" and asks you. A crash leaves the same
   state. Publishing twice is worse than publishing late.
3. **Capabilities come from what LinkedIn granted**, never from what was asked for.
4. **Live updates are rows, not messages.** An event is written in the same transaction as the change, numbered in
   commit order, so a page that reconnects catches up and never sees something that was rolled back.
   Server-sent events, not WebSockets: traffic goes one way. A browser allows six connections to a site, so one tab
   holds the stream and passes changes to the others (`frontend/src/lib/liveFeed.ts`).
5. **The extension never touches LinkedIn's pages.** No content scripts and no LinkedIn host permission. When you click
   its button it reads the address of the current tab (`activeTab`) and asks ConnectIQ what you already know. It pairs with
   a code you type into ConnectIQ, and holds a token that can only look up, add notes and save links.
6. **Secrets.** LinkedIn tokens are encrypted (Fernet, `TOKEN_ENCRYPTION_KEY`); extension tokens and pairing codes are
   stored only as hashes. None are logged.
7. **No automatic follow-ups.** Nothing sets a date to write again except you, and to someone who hasn't answered that
   needs a written reason (`outreach.unanswered`). Rankings leave out people who never answered.
8. **Chats are read from two places, stored in neither twice.** `GET /inbox` merges imported LinkedIn messages with the
   ones logged in outreach, one thread per person, when it is asked. LinkedIn has no API for private messages, so
   chats are as new as the last archive import.
9. **Saved posts are looked up logged out.** Only the post's link goes to Bright Data. Text is stored on the saved item and
   pictures in `saved_media` (LinkedIn's picture links expire), fetched only from LinkedIn's picture host and checked by
   their first bytes. Comments by other people are not kept. A post that isn't public stays a plain link.
10. **Account links work once and are stored as hashes.** The token sits after `#` in the address, which browsers don't send
    to servers, so it never reaches a log. Opening a link changes nothing until a button is pressed, because mail scanners
    open links. A reset request does the same work whether or not the address has an account.
11. **Deleting an account happens in the worker.** A large account takes longer than a web request may. The request closes
    the account in one transaction (sessions, extensions, LinkedIn and planned posts included); the worker then deletes the
    row and the database cascades to everything it owns. A test fails if a table with an owner is ever left out.
