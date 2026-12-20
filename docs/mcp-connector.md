# ConnectIQ MCP connector

Lets Claude (or any MCP client) ask ConnectIQ about your network instead of browsing LinkedIn: one query returns
the matching people, which is faster and uses far fewer tokens than reading profiles.

It is **read-only**. Every tool runs in a `READ ONLY` database transaction, sees only the account named by
`MCP_OWNER_EMAIL`, and never returns email addresses (the same rule as the in-app assistant).

## Tools

| Tool | What it answers |
|---|---|
| `find_people` | People by text, country, city, company, industry, seniority, contacted or not, connection dates |
| `person_details` | One person: each field with how sure it is (verified, unverified, inferred) and its source, company, messages, outreach |
| `network_breakdown` | Your network by country, city or industry, with how many have no value yet |
| `daily_priorities` | The latest Daily Priorities ranking for a goal, with reasons and next steps |
| `my_activity` | Who you contacted, replies, applications, waiting, overdue follow-ups, next steps |
| `linkedin_posts` | Your Content Studio posts: next, this or next week, one day, search, published, ideas |

## Set up

1. In `.env` (git-ignored), set your ConnectIQ login email and time zone, then restart the API:

   ```
   MCP_OWNER_EMAIL=you@example.com
   MCP_TIMEZONE=Asia/Karachi
   ```

   `docker compose up -d api`

2. Add it to Claude Code (for every project on this computer):

   ```
   claude mcp add connectiq --scope user -- docker compose -f D:/ConnectIQ/docker-compose.yml exec -T api python -m app.mcp_server
   ```

   It runs inside the `api` container over stdio, so ConnectIQ must be running (`docker compose up -d`).

3. Start a new Claude session and ask, for example, "Who in my network lives in Dubai and works in AI?".

## Notes

- Country and city are where the person lives, never their company's headquarters.
- Short words in `text` match anywhere in the name, title or company (the app's own search), so "AI" also
  matches names containing "ai". Add a country, city or company to narrow it.
- To change what is stored, use the ConnectIQ app; the connector cannot write.
