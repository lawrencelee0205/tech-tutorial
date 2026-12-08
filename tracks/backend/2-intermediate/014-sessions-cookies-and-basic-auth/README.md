# 014 · Sessions, Cookies and Basic Auth

> Track: `backend` · Level: intermediate · Time: ~25 min

## Why it matters (2 min)
HTTP is stateless: every request has to prove again who sent it. Basic auth does that by resending the password every time; sessions do it with a random ID in a cookie that points at state on the server. Both are easy to get *almost* right, and the gaps (a missing `Secure` flag, a session ID that survives login, a forgotten CSRF check) don't fail any happy-path test. They show up as account takeovers. An assistant will happily generate a login handler; knowing which cookie attributes and timeouts it needs is your job.

## Core concepts (8–10 min)

**Authentication vs authorization.** Authentication (authn) answers "who are you?": checking a password, a session, a token. Authorization (authz) answers "are you allowed to do this?": roles, ownership, permissions. This lesson is authn only; a 401 means "I don't know who you are", a 403 means "I know, and the answer is no". Authz is lesson 016.

**Basic auth.** The client sends `Authorization: Basic base64(user:password)` on every request. Base64 is an encoding, not encryption: anyone who sees the header has the password, so it is only acceptable over HTTPS. Go parses it with `r.BasicAuth()`. A failed check answers `401` with `WWW-Authenticate: Basic realm="admin"` so browsers show their login prompt. Compare credentials with `crypto/subtle.ConstantTimeCompare` (both user and password) so response time doesn't leak how close a guess was. Still a fine choice for internal tools and machine-to-machine calls behind TLS; there is no logout, no expiry and no protection against password guessing unless you add rate limiting.

**Server-side sessions.** Log in once, then carry an opaque ID:

```
POST /login (user, password) ─► check hash (lesson 013)
                              ─► id = base64url(32 bytes from crypto/rand)
                              ─► store[id] = {userID, createdAt, lastSeen}
◄─ Set-Cookie: __Host-session=<id>; Path=/; HttpOnly; Secure; SameSite=Lax
GET /me  Cookie: __Host-session=<id> ─► store[id] exists and not expired? ─► userID
```

| Cookie attribute | Why |
|---|---|
| `HttpOnly` | JavaScript can't read it, so an XSS bug can't steal the session |
| `Secure` | only sent over HTTPS |
| `SameSite=Lax` | not sent on cross-site POSTs and subrequests (first CSRF defence); `Strict` also drops it on cross-site links; `None` sends it everywhere and requires `Secure` |
| `Path=/` | sent for the whole site |
| `Max-Age` / `Expires` | how long the browser keeps it; neither = until the browser closes. `Max-Age` (seconds) wins over `Expires` (a date) |
| `__Host-` name prefix | browser rejects it unless `Secure`, `Path=/` and no `Domain`, so subdomains can't plant or overwrite it |

**Session lifecycle rules:**
- **Two timeouts.** Idle (e.g. 30 min since last request) and absolute (e.g. 8 h since login, however active). Enforce both on the server; the cookie lifetime is only a hint to the browser.
- **Rotate the ID on login** and on any privilege change (sudo mode, role change). Otherwise an attacker who planted a known ID before login now owns a logged-in session (*session fixation*).
- **Logout deletes the server-side record**, then expires the cookie. Clearing only the cookie leaves any stolen copy working.

**CSRF.** Browsers attach cookies automatically, so a form on `evil.example` can POST to your site *as the user*. Defences, in layers: `SameSite=Lax` or `Strict`; for unsafe methods (POST, PUT, PATCH, DELETE) reject requests whose `Origin` header isn't yours; and for older browsers or same-site subdomains, a CSRF token (synchronizer token stored in the session, or double-submit cookie) that the attacker's page can't read. Go 1.25 adds `http.CrossOriginProtection` for the Origin/`Sec-Fetch-Site` check; this module targets 1.24, so you write it yourself. Basic auth and bearer tokens in headers aren't sent automatically, so they don't have this problem.

**Sessions vs tokens (teaser for 015).** Sessions are trivially revocable (delete the row) and the cookie is tiny, but every request needs a store lookup, and once you run more than one instance that store must be shared (Redis, a DB table). Signed tokens skip the lookup and pay for it in revocation.

## Hands-on (10–15 min)
Implement `BasicAuth` (with constant-time `checkCredentials`), `NewSessionID`, the `Store` methods `Create`/`Get`/`Delete` (idle and absolute timeouts, injectable clock), `SetSessionCookie`/`ClearSessionCookie`, `RequireSession`, `Login` (rotates the ID) and `Logout` in `exercise/auth.go`.

```bash
cd tracks/backend
go test -race ./2-intermediate/014-sessions-cookies-and-basic-auth/exercise/
```

Done = `ok`. Stuck for 10+ minutes? Look at `solution/`. Then delete the `store.Delete` line from `Login` and predict which test fails before you run it.

## Check yourself
1. Why is `Authorization: Basic YWxpY2U6czNjcmV0` over plain HTTP as bad as sending the password in clear text?
2. A user logs in, keeps clicking every 10 minutes for two days, and is never logged out. Which timeout is missing?
3. Your session cookie is `HttpOnly; Secure; SameSite=Lax`. Is a cross-site `<form method="POST">` to `/transfer` sent with the cookie? And a cross-site `GET /transfer?to=mallory`?
4. Why must `Login` delete the old session instead of just updating its user ID?

<details>
<summary>Answers</summary>

1. Base64 is a reversible encoding with no key: `echo YWxpY2U6czNjcmV0 | base64 -d` prints `alice:s3cret`. Anyone on the path reads the password, and because it is sent on every request, there are many chances to catch it. Basic auth is only acceptable over TLS.
2. The absolute timeout. The idle timeout keeps resetting on activity, so only a cap on total lifetime since login forces re-authentication (and limits how long a stolen cookie is useful).
3. The POST is not sent with the cookie: `Lax` blocks cross-site cookies on unsafe methods. The GET *is* sent with it if it's a top-level navigation (a link click), which is why state-changing actions must never be GETs. `Lax` assumes GETs are safe.
4. Session fixation: if the attacker knows the ID from before login (they planted it via a link or a subdomain), keeping the same ID, even with a new user attached, hands them the logged-in session. A fresh random ID they've never seen breaks that.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (Basic auth done right, session IDs and the store, cookie attributes, timeouts and rotation, CSRF, scaling sessions), each with a drill
- [OWASP Session Management Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)
- [OWASP CSRF Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)
- [MDN: Using HTTP cookies](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Cookies)
- [`net/http`: `Cookie`](https://pkg.go.dev/net/http#Cookie) and [`Request.BasicAuth`](https://pkg.go.dev/net/http#Request.BasicAuth)

## Next
→ [015 · Token Auth and JWT](../015-token-auth-and-jwt/)
