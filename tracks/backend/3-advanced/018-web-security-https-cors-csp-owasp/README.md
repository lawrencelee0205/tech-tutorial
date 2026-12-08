# 018 · Web Security: HTTPS, CORS, CSP and OWASP

> Track: `backend` · Level: advanced · Time: ~30 min

## Why it matters (2 min)
Most breaches don't need clever exploits. They need a missing header, a CORS config that reflects any origin, a query built with string concatenation, or an admin port left open. Each fix is a few lines; knowing which few lines, and which "fixes" are useless, is the skill. AI tools happily generate `Access-Control-Allow-Origin: *` or a `strings.HasSuffix` origin check that looks fine and isn't, so you need to recognise the mistakes on sight.

## Core concepts (10–12 min)

**HTTPS (TLS)** gives three things: *confidentiality* (nobody on the path can read the traffic), *integrity* (nobody can change it) and *server authentication* (the certificate, signed by a CA the browser trusts, proves you are talking to `api.example.com`). Get certificates for free from Let's Encrypt via ACME. Require TLS 1.2 at least and prefer 1.3. Usually TLS ends at the load balancer, so your Go server sees plain HTTP and the balancer adds `X-Forwarded-Proto: https`. Trust that header only from your own balancer: any client can send it.

**HSTS** (`Strict-Transport-Security: max-age=31536000; includeSubDomains`) tells the browser "only ever use HTTPS for this host", which stops downgrade attacks on later visits. Send it only on HTTPS responses.

**Harden `http.Server`** (timeouts and body limits are from [007](../../2-intermediate/007-middleware/)):

```go
srv := &http.Server{
    Addr:              ":8443",
    Handler:           Chain(mux, SecurityHeaders(cfg), CORS(corsCfg)),
    TLSConfig:         &tls.Config{MinVersion: tls.VersionTLS12},
    ReadHeaderTimeout: 5 * time.Second, // slowloris
}
// and in handlers: r.Body = http.MaxBytesReader(w, r.Body, 1<<20)
```

**Security headers** are cheap browser-side defences:

| Header | Value | Stops |
|---|---|---|
| `Content-Security-Policy` | `default-src 'self'; frame-ancestors 'none'` | injected scripts loading or running (XSS), clickjacking |
| `X-Content-Type-Options` | `nosniff` | browser treating an uploaded `.txt` as script |
| `Referrer-Policy` | `strict-origin-when-cross-origin` | full URLs (with tokens) leaking to other sites |
| `Cross-Origin-Opener-Policy` | `same-origin` | other windows getting a handle to yours |

**CORS.** The browser's *same-origin policy* stops `evil.com`'s JavaScript from reading responses from `api.example.com`. CORS lets you *relax* that for chosen origins. It does not protect your server: the request still arrives, and `curl` ignores CORS entirely. Rules:
- Echo `Origin` back in `Access-Control-Allow-Origin` only if it is *exactly* in an allowlist. `HasSuffix(origin, "example.com")` also matches `evilexample.com`.
- `*` can't be combined with credentials, and reflecting any origin with `Allow-Credentials: true` lets every site read your users' data.
- Always add `Vary: Origin` so caches don't serve one origin's answer to another.
- Non-simple requests (JSON bodies, `Authorization`, `DELETE`) send a *preflight* `OPTIONS` first.
- CORS is not CSRF protection: see [014](../../2-intermediate/014-sessions-cookies-and-basic-auth/).

**OWASP Top 10 (2021)** is the checklist of the most common web risks ([DEEP-DIVE](DEEP-DIVE.md#5-the-owasp-top-10-as-a-checklist) maps all ten to defences). Most of them were covered earlier in this track: broken access control in [016](../../2-intermediate/016-authorization-rbac-and-ownership/), auth in [013](../../2-intermediate/013-password-hashing/)–[017](../017-oauth2-and-openid-connect/). Injection is one rule: never build queries with strings, use placeholders, `db.QueryContext(ctx, "SELECT ... WHERE id = $1", id)`.

## Hands-on (10–15 min)
Implement `IsHTTPS`, `SecurityHeaders` (HSTS only over HTTPS), `CORS` (exact allowlist, `Vary: Origin`, preflight answered with 204) and `RedirectHTTPS` in `exercise/security.go`.

```bash
cd tracks/backend
go test -race ./3-advanced/018-web-security-https-cors-csp-owasp/exercise/
```

Done = `ok`. Stuck for 10+ minutes? Look at `solution/`. Then read `TestCORSRejectsLookalikeOrigins` and work out which origin a `strings.Contains` check would let through.

## Check yourself
1. Your API sets `Access-Control-Allow-Origin` to whatever `Origin` the request sends, plus `Access-Control-Allow-Credentials: true`. What can an attacker do?
2. A request from a disallowed origin reaches your `DELETE /orders/7` handler and the order is deleted. Is CORS broken?
3. Your service sits behind a load balancer that terminates TLS. Why not just set `TrustProxy: true` everywhere?

<details>
<summary>Answers</summary>

1. Any website the victim visits can call your API with the victim's cookies and read the responses: their profile, orders, tokens. It is the CORS equivalent of having no same-origin policy at all. Echo only exact allowlist matches.
2. No. CORS only controls whether the browser lets the page *read* the response. A disallowed `DELETE` from a browser would be stopped by the preflight, but a form POST, or `curl`, reaches the server anyway. Authorization ([016](../../2-intermediate/016-authorization-rbac-and-ownership/)) and CSRF defences ([014](../../2-intermediate/014-sessions-cookies-and-basic-auth/)) protect the server.
3. If the service is also reachable directly (another port, internal network, a misconfigured balancer that passes the client's header through), anyone can send `X-Forwarded-Proto: https` and change your security decisions. Trust it only when the only path in is through a proxy that overwrites it.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (TLS and certificates, HSTS and server hardening, CSP and other headers, CORS, the OWASP Top 10, a server security checklist), each with a drill
- [MDN: CORS](https://developer.mozilla.org/en-US/docs/Web/HTTP/CORS)
- [MDN: Content Security Policy](https://developer.mozilla.org/en-US/docs/Web/HTTP/CSP)
- [OWASP Top 10](https://owasp.org/Top10/)
- [OWASP HTTP Headers Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/HTTP_Headers_Cheat_Sheet.html)

## Next
→ That's the end of the backend track. Revisit the lessons whose "Check yourself" questions still feel shaky, then build something end to end: a small service that uses every lesson (JSON API, middleware with security headers and CORS, password login with sessions or JWTs, per-object authorization, structured logs with trace IDs, retries with a circuit breaker, profiling, graceful shutdown) and run `govulncheck` on it before you call it done.
