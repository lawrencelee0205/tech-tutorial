# 018 · Deep dive: Web Security: HTTPS, CORS, CSP and OWASP

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/` you can check with `go test -race`.

Contents:
1. [TLS and certificates](#1-tls-and-certificates)
2. [HSTS and hardening `http.Server`](#2-hsts-and-hardening-httpserver)
3. [Content-Security-Policy and other headers](#3-content-security-policy-and-other-headers)
4. [CORS in detail](#4-cors-in-detail)
5. [The OWASP Top 10 as a checklist](#5-the-owasp-top-10-as-a-checklist)
6. [Server security checklist](#6-server-security-checklist)

---

## 1. TLS and certificates

### What TLS gives you
| Property | Meaning | Without it |
|---|---|---|
| Confidentiality | traffic is encrypted | anyone on the Wi-Fi reads passwords and session cookies |
| Integrity | tampering is detected | an ISP or attacker injects scripts or ads into responses |
| Server authentication | the certificate proves the host name | a fake `api.example.com` collects your users' logins |

TLS does *not* authenticate the client (unless you use mutual TLS), and it does nothing once data reaches your server: SQL injection over HTTPS is still SQL injection.

### Certificates and the chain of trust
Your certificate says "this public key belongs to `api.example.com`" and is signed by an intermediate CA, which is signed by a root CA that ships in the browser or OS trust store. The client walks that chain. So the server must send its certificate *and* the intermediates (the "full chain" file); a missing intermediate works in some browsers and fails in others, which is a classic confusing outage.

Let's Encrypt issues free 90-day certificates over the **ACME** protocol: the ACME client proves you control the domain (an HTTP file or a DNS record), then fetches the certificate and renews it automatically. Short lifetimes are a feature: automation is forced, so renewals don't depend on someone's calendar. In Go, `golang.org/x/crypto/acme/autocert` does this inside the server; most teams let the load balancer or ingress (cert-manager on Kubernetes) handle it instead.

### Versions and ciphers
Require TLS 1.2 at least; TLS 1.0 and 1.1 are deprecated (RFC 8996). Prefer 1.3: faster handshake, and only modern ciphers exist. Go's defaults are already good: since Go 1.22 the server default minimum is 1.2, and Go picks safe cipher suites itself. Setting `MinVersion` explicitly documents the decision and survives someone copying the config to an older toolchain. Don't hand-pick `CipherSuites` unless a compliance rule forces you to.

### TLS termination and `X-Forwarded-Proto`
```
browser ──HTTPS──► load balancer ──HTTP──► Go service
                   adds X-Forwarded-Proto: https
                        X-Forwarded-For: <client IP>
```

Behind a balancer `r.TLS` is `nil`, so the service needs the header to know the client used HTTPS (for HSTS, `Secure` cookies, redirects). The header is only as trustworthy as the path: if the service is also reachable directly, or the balancer appends instead of overwriting, clients control it. The same applies to `X-Forwarded-For` and rate limiting by IP. Encrypting the hop from balancer to service as well (re-encryption or a service mesh with mTLS) is the "zero trust" option when the internal network is shared.

**Drill:** make `IsHTTPS` stricter for proxy chains. `X-Forwarded-Proto` can hold a comma-separated list when several proxies append (`"https, http"`); only the *last* value was set by your own proxy. Change `IsHTTPS` to look at the last comma-separated value, trimmed. Add a test that `"http, https"` with `TrustProxy: true` gets HSTS and `"https, http"` does not.

---

## 2. HSTS and hardening `http.Server`

### HSTS
Without HSTS, a user typing `example.com` makes a first request over plain HTTP, and an attacker on the network can answer it (SSL stripping). `Strict-Transport-Security` tells the browser to rewrite every future `http://` URL for that host to `https://` before sending anything, and to refuse to click through certificate errors.

| Directive | Meaning | Care needed |
|---|---|---|
| `max-age=31536000` | remember for a year (in seconds) | start with minutes while testing; a long value can't be revoked from the server |
| `includeSubDomains` | apply to every subdomain too | breaks any subdomain still serving plain HTTP (old intranet, printer UI) |
| `preload` | ask to be compiled into browsers via hstspreload.org | needs `includeSubDomains` and `max-age` of at least a year; removal takes months |

Browsers ignore HSTS received over plain HTTP (an attacker could inject it), which is why the exercise sends it only when `IsHTTPS` is true. Pair it with a redirect from port 80 (`RedirectHTTPS`) so first-time visitors get to HTTPS and see the header.

### A hardened server
```go
srv := &http.Server{
	Addr:    ":8443",
	Handler: Chain(mux, SecurityHeaders(hcfg), CORS(ccfg)), // Chain from lesson 007
	TLSConfig: &tls.Config{
		MinVersion: tls.VersionTLS12,
	},
	ReadHeaderTimeout: 5 * time.Second,
	ReadTimeout:       30 * time.Second,
	WriteTimeout:      30 * time.Second,
	IdleTimeout:       120 * time.Second,
	MaxHeaderBytes:    64 << 10,
}
log.Fatal(srv.ListenAndServeTLS("fullchain.pem", "privkey.pem"))
```

The timeouts and why `ReadHeaderTimeout` matters are covered in [007 section 6](../../2-intermediate/007-middleware/DEEP-DIVE.md#6-timeouts). Cap request bodies with `http.MaxBytesReader` or `http.MaxBytesHandler` (007 section 1): without it, one client streaming gigabytes into `json.NewDecoder(r.Body)` eats your memory.

### Redirecting HTTP
`RedirectHTTPS` uses 308, not 301: browsers turn a redirected `POST` into a `GET` on 301/302, but keep the method and body on 307/308. It also takes a `canonicalHost`, because `r.Host` comes from the client: a redirect built from it can send users to `https://evil.example/...` if some cache or proxy is fooled into storing it.

**Drill:** add `func PlainHTTPHandler(canonicalHost string) http.Handler` that you'd run on port 80. It serves `GET /.well-known/acme-challenge/` paths with a 404 placeholder (in real life, the ACME client's handler) and redirects everything else using `RedirectHTTPS(canonicalHost, false)`. Test both paths with `httptest.NewRequest`.

---

## 3. Content-Security-Policy and other headers

### What CSP does
CSP tells the browser which sources a page may load scripts, styles, images, frames and connections from. If an attacker manages to inject `<script>` into your HTML (XSS), a strict CSP stops it from running. It is a second line of defence: you still escape output (`html/template` does it for you), but CSP limits the damage when you miss something.

```
Content-Security-Policy: default-src 'self'; script-src 'self' 'nonce-r4nd0m'; object-src 'none';
                         base-uri 'self'; frame-ancestors 'none'; report-to csp
```

| Directive | Effect |
|---|---|
| `default-src 'self'` | fallback for every fetch type: same origin only |
| `script-src 'nonce-...'` | only `<script nonce="...">` tags with this request's random nonce run; no inline `onclick=` |
| `object-src 'none'` | no plugins (`<object>`, `<embed>`) |
| `base-uri 'self'` | injected `<base href>` can't redirect relative script URLs |
| `frame-ancestors 'none'` | nobody may frame this page (clickjacking) |

Avoid `'unsafe-inline'` and `'unsafe-eval'` in `script-src`: they switch most of the protection off. A nonce must be fresh and random per response (16 bytes from `crypto/rand`, base64), never a constant.

For a pure JSON API, `default-src 'none'; frame-ancestors 'none'` is enough: the response should never be rendered as a page anyway.

### Rolling it out
Adding CSP to an existing site usually breaks something (an analytics snippet, an inline style). Ship it first as `Content-Security-Policy-Report-Only`: the browser reports violations to your `report-to` / `report-uri` endpoint but blocks nothing. Fix or allow what shows up, then switch to the enforcing header.

### The other headers
| Header | Notes |
|---|---|
| `X-Content-Type-Options: nosniff` | browser trusts your `Content-Type` instead of guessing; stops an uploaded "image" running as script |
| `Referrer-Policy: strict-origin-when-cross-origin` | other sites see only your origin, never paths or query strings with tokens |
| `frame-ancestors` vs `X-Frame-Options: DENY` | same goal; `frame-ancestors` is the modern, more flexible one. Send both if you support very old browsers |
| `Permissions-Policy: camera=(), geolocation=()` | turns off powerful browser features your pages don't use |
| `Cross-Origin-Opener-Policy: same-origin` | pages you open (or that open you) can't keep a reference to your window; blocks some cross-window attacks |
| `X-XSS-Protection` | obsolete; don't send it (or send `0`) |

**Drill:** add a `CSPNonce bool` field to `HeadersConfig`. When true, `SecurityHeaders` generates 16 random bytes per request, base64-encodes them, stores the nonce in the request context (`NonceFrom(ctx) string`, using the key pattern from 007 section 3), and appends `; script-src 'self' 'nonce-<value>'` to the CSP. Test that two requests get different nonces and that the handler sees the same nonce that appears in the header.

---

## 4. CORS in detail

### Same-origin policy first
An origin is scheme + host + port: `https://app.example.com` and `https://app.example.com:8443` are different origins. By default a page's JavaScript can *send* requests anywhere but can only *read* responses from its own origin. CORS headers let your server say "this other origin may read my responses too". It relaxes browser protection; it never adds server-side protection.

### Simple vs preflighted
| Kind | When | What the browser does |
|---|---|---|
| Simple | `GET`/`HEAD`/`POST` with only basic headers and `Content-Type` of form or `text/plain` | sends the request straight away; hides the response from the page unless `Access-Control-Allow-Origin` matches |
| Preflighted | anything else: `PUT`/`DELETE`, `Content-Type: application/json`, `Authorization` header | first sends `OPTIONS` with `Access-Control-Request-Method` (and `-Headers`); sends the real request only if the answer allows it |

That is why the exercise answers preflight with 204 and never calls `next`: the handler has nothing to do with it, and running business logic on `OPTIONS` is a bug. `Access-Control-Max-Age` lets the browser cache the preflight answer (browsers cap it, Chrome at 2 hours) so every call doesn't cost two round trips.

### Getting origin matching right
```go
// Wrong: all of these pass for "https://evil-example.com" or "https://example.com.attacker.io"
strings.HasSuffix(origin, "example.com")
strings.HasPrefix(origin, "https://example.com")
strings.Contains(origin, "example.com")
regexp.MustCompile(`https://.*.example.com`) // unescaped dot

// Right: exact match against a list from config
slices.Contains(cfg.AllowedOrigins, origin)
```

Never allowlist `null`: sandboxed iframes and `file://` pages send `Origin: null`, so any attacker can produce it.

### Credentials
Cookies and HTTP auth are only sent cross-origin when the page asks (`fetch(url, {credentials: "include"})`) *and* the server answers with `Access-Control-Allow-Credentials: true` and a specific origin. Browsers reject `*` with credentials, so lazy code "fixes" it by reflecting the request's `Origin`. That gives every website on the internet read access to your users' data. The exercise refuses: with credentials, `*` matches nothing.

### `Vary: Origin`
The response differs by `Origin`. If a CDN caches the answer for `https://app.example.com` and serves it to `https://admin.example.com`, the browser sees the wrong `Access-Control-Allow-Origin` and blocks the call, or, with a permissive config, the wrong origin gets access. `Vary: Origin` on every response (even ones without CORS headers) makes caches key on it.

### CORS is not CSRF protection
CSRF is about the browser *sending* a request with the victim's cookies; CORS is about *reading* the response. A cross-site HTML form `POST` is a simple request and goes through whatever your CORS config says. Use `SameSite` cookies and CSRF tokens ([014](../../2-intermediate/014-sessions-cookies-and-basic-auth/)), and require a non-simple content type (`application/json`) on state-changing endpoints so a form can't produce it.

**Drill:** add `ExposedHeaders []string` to `CORSConfig`. On non-preflight responses for allowed origins, set `Access-Control-Expose-Headers` to them joined with `", "` (by default the page can read only a few safe response headers, so `X-Request-ID` or `Location` is invisible to JavaScript without this). Test that it appears for an allowed origin, not for a disallowed one, and not on preflight.

---

## 5. The OWASP Top 10 as a checklist

The [OWASP Top 10](https://owasp.org/Top10/) ranks the most common web application risks from real breach data. The 2021 list is below; a 2025 update exists with similar themes (it adds software supply chain failures and mishandling of exceptional conditions, and folds SSRF into broken access control), so the defences still apply.

| # | Risk (2021) | Main defence | Where in this track |
|---|---|---|---|
| A01 | Broken access control | check ownership on every object, deny by default | [016](../../2-intermediate/016-authorization-rbac-and-ownership/) |
| A02 | Cryptographic failures | TLS everywhere, HSTS, slow password hashes, no home-made crypto | [013](../../2-intermediate/013-password-hashing/), section 1 |
| A03 | Injection (SQL, command, XSS) | parameterized queries, `html/template`, no shell strings | below |
| A04 | Insecure design | threat model before coding; rate limits and limits on business flows | section 6 |
| A05 | Security misconfiguration | security headers, no debug endpoints or stack traces in prod, strict CORS | this lesson |
| A06 | Vulnerable and outdated components | `govulncheck`, update dependencies regularly | section 6 |
| A07 | Identification and authentication failures | sessions, JWT validation, MFA, login rate limits | [014](../../2-intermediate/014-sessions-cookies-and-basic-auth/), [015](../../2-intermediate/015-token-auth-and-jwt/), [017](../017-oauth2-and-openid-connect/) |
| A08 | Software and data integrity failures | verify signatures, pin dependencies (`go.sum`), protect CI | section 6 |
| A09 | Security logging and monitoring failures | structured logs of auth events, alerts, never log secrets | [004](../../1-beginner/004-errors-and-structured-logging/), [011](../011-distributed-tracing-with-otel/) |
| A10 | Server-side request forgery (SSRF) | allowlist outbound hosts, block private IPs | below |

### Injection
The data must never become code. With `database/sql`, the query text is fixed and values travel separately:

```go
// Wrong: id = "1 OR 1=1" returns every row
db.QueryContext(ctx, "SELECT name FROM users WHERE id = "+id)

// Right: placeholder ($1 for Postgres, ? for MySQL/SQLite)
db.QueryContext(ctx, "SELECT name FROM users WHERE id = $1", id)
```

Placeholders can't be used for table or column names. For a sortable column, map user input through a fixed `map[string]string` of allowed names. The same rule applies to shells (`exec.Command("convert", file)`, never `sh -c` with user input) and HTML (`html/template` escapes by context; `text/template` does not).

### SSRF
A feature like "fetch this image URL" or a webhook lets the attacker make *your server* send requests, from inside your network. Targets: `http://169.254.169.254/` (cloud metadata with credentials), `http://localhost:6379`, internal admin panels. Defences:
- allowlist the hosts you actually need to call when you can;
- otherwise resolve the name and reject loopback, private, link-local and unspecified addresses (`ip.IsLoopback() || ip.IsPrivate() || ip.IsLinkLocalUnicast() || ip.IsUnspecified()`), and do the check in a custom `net.Dialer.Control` so a DNS answer that changes between check and connect (DNS rebinding) is still caught;
- don't follow redirects blindly (`http.Client{CheckRedirect: ...}`), and don't return the fetched body or error details to the caller.

**Drill:** write `func CheckOutboundURL(raw string, allowedHosts []string) error` in the exercise package. It parses the URL, requires scheme `https`, requires `u.Hostname()` to be exactly in `allowedHosts`, and rejects any host that parses as an IP literal (`netip.ParseAddr`) regardless of the list. Table-test `https://api.partner.com/x` (ok), `http://api.partner.com` (scheme), `https://api.partner.com.evil.io` (host), `https://169.254.169.254/latest/meta-data` and `https://[::1]/` (IP literals).

---

## 6. Server security checklist

### Least privilege and least exposure
- Run as a non-root user in a minimal image (`distroless` or `scratch` with a static Go binary), with a read-only filesystem where possible.
- Give the database user only the grants the service needs; a reporting service doesn't need `DELETE`.
- Expose only the public port. Admin, metrics and `pprof` endpoints ([010](../010-profiling-with-pprof/)) listen on a separate internal port or sit behind auth, never on the public mux. Note that importing `net/http/pprof` registers its handlers on `http.DefaultServeMux`, so never serve the default mux publicly.
- Error responses say "internal error" and carry a request ID; the details go to the log ([004](../../1-beginner/004-errors-and-structured-logging/)).

### Secrets
- Never in code, Git history, container images or logs. Read them from environment variables or, better, a secret manager (Vault, AWS Secrets Manager, Kubernetes Secrets with encryption at rest) at startup.
- Rotate them, and design for rotation (accept two JWT signing keys during a switchover, see [015](../../2-intermediate/015-token-auth-and-jwt/)).
- Run a secret scanner (gitleaks, GitHub secret scanning) in CI; a key pushed once must be treated as leaked even after the commit is removed.

### Dependencies and supply chain
- `go.sum` pins exact content hashes, and the checksum database detects a tampered module. Commit it.
- `govulncheck ./...` reports known vulnerabilities, and only the ones whose vulnerable functions your code actually calls, so the output is short enough to act on. Run it in CI and on a schedule, because new CVEs appear for code you haven't changed.
- Keep the Go toolchain itself updated: many fixes land in `net/http` and `crypto/tls`.

### Abuse limits
Rate limit by user and by IP (login endpoints especially), cap request sizes and page sizes, and set timeouts everywhere ([009](../009-retries-timeouts-circuit-breakers/)). These turn many "insecure design" problems from outages into rejected requests.

**Drill:** add `func RateLimit(perSecond float64, burst int, key func(*http.Request) string) Middleware` to the exercise, using a token bucket per key kept in a mutex-protected map (stdlib only; `golang.org/x/time/rate` is the real-world choice). Over the limit, answer `429 Too Many Requests` with a `Retry-After: 1` header and don't call `next`. Test with `burst: 2`: the first two requests from one key pass, the third gets 429, and a different key still passes. Run it with `-race`.

---

## Further reading
- [MDN: Cross-Origin Resource Sharing (CORS)](https://developer.mozilla.org/en-US/docs/Web/HTTP/CORS)
- [MDN: Content Security Policy](https://developer.mozilla.org/en-US/docs/Web/HTTP/CSP)
- [MDN: Strict-Transport-Security](https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Strict-Transport-Security)
- [OWASP Top 10](https://owasp.org/Top10/)
- [OWASP Cheat Sheet Series](https://cheatsheetseries.owasp.org/) (HTTP headers, CSRF, SSRF, injection)
- [Let's Encrypt: How it works](https://letsencrypt.org/how-it-works/)
- [`crypto/tls`: `Config`](https://pkg.go.dev/crypto/tls#Config)
- [Go: Security best practices](https://go.dev/doc/security/best-practices)
- [Go: Vulnerability management (`govulncheck`)](https://go.dev/doc/security/vuln/)

Back to [the lesson](README.md).
