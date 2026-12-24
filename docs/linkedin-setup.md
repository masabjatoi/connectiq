# Connecting LinkedIn

ConnectIQ uses LinkedIn's official API for two things: knowing which account is connected, and publishing your own
approved posts. Both are self-serve. You need about ten minutes and a LinkedIn company page to attach the app to
(LinkedIn asks for one; a page you create for yourself is fine).

1. Open https://www.linkedin.com/developers/apps and create an app.
2. On **Products**, add **Sign In with LinkedIn using OpenID Connect** and **Share on LinkedIn**.
3. On **Auth**, add this redirect URL exactly:
   `http://localhost:8080/api/v1/integrations/linkedin/callback`
4. Generate the key that encrypts stored tokens:
   `docker compose exec api python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`
5. Put the three values in `.env` (never in chat, never in Git):
   `LINKEDIN_CLIENT_ID`, `LINKEDIN_CLIENT_SECRET`, `TOKEN_ENCRYPTION_KEY`.
6. `docker compose up -d`, then open **Integrations** (in the account menu) and press **Connect LinkedIn**.

LinkedIn's access lasts 60 days and ordinary apps get no refresh token, so you reconnect about every two months.
ConnectIQ warns you before and after. Scheduled posts wait for you; none are sent with an expired connection.

## What LinkedIn doesn't offer ordinary apps

| Wanted | LinkedIn's rule | What ConnectIQ does instead |
|---|---|---|
| Read your connections | No API | Import your LinkedIn data export |
| Read or send messages | No API | Import messages from the export, log a conversation by hand, send from LinkedIn yourself |
| Likes and comments on your posts | `r_member_social`, approved partners only | Record results by hand |
| Publish as a company page | Community Management API, after review | Not built until access is granted |

The Integrations page shows the same list, decided from what LinkedIn actually granted.
