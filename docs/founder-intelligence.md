# Founder intelligence

Finds the founders in your network, keeps startup founders you don't know yet in a separate list, and holds what is
publicly known about each one: findings with sources, up to three ideas, an approach and a drafted message.
**Nothing here contacts anyone.** A draft goes to Outreach, where you approve it and send it yourself.

## How a founder is classified

- **Claimed**: their LinkedIn title says so. That is all it proves.
- **Confirmed**: a public page other than LinkedIn names them as a founder, or you confirmed it yourself.
- Connections and new discoveries are never mixed. When a discovery later becomes a connection, the two are linked.
- Companies on your "leave out" list (Founders → Settings) are hidden and can't be drafted to.
- Someone you wrote to who hasn't answered can't be drafted to again.

## How it is built

| Part | File in `backend/app/modules/founders` | Job |
|---|---|---|
| Rules | `classify.py`, `places.py`, `scoring.py`, `messages.py` | Pure functions: who counts, where, the score, message rules |
| Service | `service.py` | All reads and writes, always limited to the signed-in account |
| Agent | `agent.py`, `tasks.py` | Research and startup search, in the worker, only when you start them |
| API | `router.py` | `/api/v1/founders/...` |

The score is out of 100 and made of eight parts that each say why. A title earns nothing, there is no tier without
research, and the relationship is worth 5 points and shown separately.

## The research agent

Two web searches and one page read per person, then two model calls. The checks are in code, not left to the model:
a fact is kept only if its quote is on the page it names; ideas may only use findings that passed; a message that
breaks the rules is dropped; too little evidence is saved as "not enough evidence". Only a public name and company
name leave the server, never messages, emails or notes. People researched in the last 60 days are skipped.

It needs `TAVILY_API_KEY` and an assistant model. Without them the pages still work and you can add findings by hand.

## Migration 0017

Adds `founders`, `founder_findings`, `founder_ideas`, `founder_settings` and `activities.founder_id`. It changes no
existing row. Back up and deploy as in the [runbook](runbook.md).

To undo it, while the newer image is still built: `docker compose run --rm migrate alembic downgrade 0016`. This
**deletes all founder research, ideas and settings**; contacts, outreach, drafts and logged activities stay.
Then deploy the earlier version.
