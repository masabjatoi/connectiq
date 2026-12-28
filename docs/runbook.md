# Runbook

## Deploy

```bash
docker compose exec -T db sh -c 'pg_dump -Fc -U "$POSTGRES_USER" -d "$POSTGRES_DB"' > data/backups/before-deploy.dump
docker compose up -d --build --wait
docker compose restart web        # nginx remembers the API's old address
```

Check: `docker compose ps` (all healthy) and `curl http://localhost:8080/api/v1/meta/categories`.

## Roll back

1. Check out the earlier version and deploy it as above. Migration 0014 only added tables, so older code runs on it.
2. Only if the tables must go too, while the newer image is still built:
   `docker compose run --rm migrate alembic downgrade 0016` deletes the founder research ([details](founder-intelligence.md));
   `0015` removes email confirmation and pending reset links; going on to
   `0013` **deletes the LinkedIn connection, publication
   history, paired extensions and the event log.** Contacts and posts are not touched.
3. Last resort, a restore replaces everything since the backup:
   `docker compose exec -T db sh -c 'pg_restore --clean --if-exists -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < data/backups/<file>.dump`

## When something is wrong

| You see | Likely cause | Do |
|---|---|---|
| Posts stay "Scheduled" past their time | `publisher` isn't running | `docker compose ps publisher`, then `docker compose logs publisher` |
| "Needs check" | LinkedIn didn't confirm a post | Look at your profile, answer the question on the post |
| "The LinkedIn connection expired" | 60 days passed, or access was withdrawn | Reconnect on Integrations, then Try again |
| "The stored token can't be read (the encryption key changed)" | `TOKEN_ENCRYPTION_KEY` changed | Put the old key back, or reconnect |
| Nobody gets reset or confirmation emails | `SMTP_*` or `EMAIL_FROM` missing or wrong | `docker compose logs worker`, look for `auth.link_not_sent`. Meanwhile: `docker compose exec api python -m app.account_link reset <email>` |
| A deleted account's address is "already used" | The worker hasn't deleted it yet | Check `worker` is running; an hourly sweep finishes any that were missed |
| 502 after a deploy | nginx has the old API address | `docker compose restart web` |
| Extension says "disconnected" | Revoked, or 90 days passed | Pair again from its settings |

Every log line is JSON with a `request_id`, the same one shown in error responses. Logs never hold tokens, passwords,
names or message text. `/healthz` and `/readyz` are on the API container's port 8000 (not through nginx).
There is no metrics server or alerting: failures show in the app, in logs and in `docker compose ps`.

## Tests

```bash
docker compose --profile test run --rm tests       # backend
cd frontend && npm run lint && npm test && npm run build
cd extension && npm run lint && npm test && npm run build
cd e2e && npm ci && npm test                        # whole app in a browser, on a throwaway copy (port 8090)
```

`KEEP=1 npm test` in `e2e` leaves the copy running; `node perf.mjs` then times the main pages with 7,000 people.
Put the computer's sleep off during long runs: a pairing or session can really expire while it sleeps.
