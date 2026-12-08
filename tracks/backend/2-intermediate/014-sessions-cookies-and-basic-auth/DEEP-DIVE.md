# 014 · Deep dive: Sessions, Cookies and Basic Auth

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/` you can check with `go test -race`.

Contents:
1. [Basic auth done right](#1-basic-auth-done-right)
2. [Session IDs and the store](#2-session-ids-and-the-store)
3. [Cookie attributes](#3-cookie-attributes)
4. [Timeouts, rotation and logout](#4-timeouts-rotation-and-logout)
5. [CSRF](#5-csrf)
6. [Scaling sessions, and the road to tokens](#6-scaling-sessions-and-the-road-to-tokens)

---

## 1. Basic auth done right

### The wire format
```
Authorization: Basic YWxpY2U6czNjcmV0      // base64("alice:s3cret")
```

The username can't contain `:`; the password can. `r.BasicAuth()` decodes the header and splits at the first colon, returning `ok == false` for a missing or malformed header. The challenge on failure:

```
HTTP/1.1 401 Unauthorized
WWW-Authenticate: Basic realm="admin", charset="UTF-8"
```

`realm` is a label for the protected area (browsers show it, and cache credentials per realm). `charset="UTF-8"` (RFC 7617) tells clients to encode non-ASCII credentials as UTF-8. Without `WWW-Authenticate`, a 401 is technically incomplete and browsers won't show a prompt.

### Why constant-time, and why hash first
`user == want` stops at the first differing byte, so with enough samples an attacker can measure how many leading bytes they got right. `subtle.ConstantTimeCompare` always looks at every byte, but returns immediately when the *lengths* differ, which leaks the length. Hashing both sides with SHA-256 first gives two 32-byte inputs, so nothing leaks.

Comparing the username matters too: if unknown users fail fast and known users take longer, the endpoint becomes a username oracle. The exercise loops over every entry and combines results with `&` and `|` (no early `return`) so the time depends only on the number of users. A plain map lookup would be fine in practice for a handful of accounts; the loop just makes the point explicit.

In real code the map holds password *hashes* (lesson 013), and `bcrypt.CompareHashAndPassword` or `argon2` is already constant-time with respect to the password. Then the remaining leak is "unknown user returns instantly, known user takes 100 ms of hashing". Fix it by running the hash against a dummy hash for unknown users.

### When Basic auth is fine
| Fits | Doesn't fit |
|---|---|
| internal admin pages behind a VPN, with TLS | public user logins |
| machine-to-machine (CI calling a registry, a metrics scraper) | anything needing logout, MFA or "remember me" |
| quick protection for a staging site | browsers on shared machines (credentials are cached until the browser closes) |

Every request carries the long-lived secret, so a leak in any log, proxy or crash dump exposes it. Never log the `Authorization` header.

**Drill:** add a `TestBasicAuthBodyLeaksNothing`: assert the response body for a wrong password does not contain the attempted password or the word `alice`. Then add a case to `TestBasicAuth` with a password containing a colon (`"a:b:c"` in the map, sent via `req.SetBasicAuth("alice", "a:b:c")`) and confirm `r.BasicAuth()` splits only at the first colon.

---

## 2. Session IDs and the store

### What makes a good session ID
| Property | How |
|---|---|
| Unguessable | 32 bytes (256 bits) from `crypto/rand`. OWASP's floor is 64 bits of entropy; 256 leaves no doubt |
| Opaque | carries no meaning (not a user ID, not a timestamp); everything lives server-side |
| Cookie-safe | `base64.RawURLEncoding`: only `A-Z a-z 0-9 - _`, no padding `=` |

Never use `math/rand` for IDs: its output is predictable from a few samples. Since Go 1.24, `crypto/rand.Read` never returns an error in practice (it crashes the program instead if the OS source fails), but keeping the `error` return costs nothing and keeps the code portable to older versions. Go 1.24 also added `rand.Text()`, which returns a 26-character base32 string with 128 bits of randomness, a fine alternative.

### The store
`Store` is a `map[string]Session` behind a `sync.Mutex`. `Get` needs the write lock, not a `RWMutex` read lock, because it mutates (bumps `LastSeen`, deletes expired entries). `Session` is a value type, so `Get` returns a copy; callers can't change the stored record by accident, and the bump must be written back with `s.sessions[id] = sess`.

The clock is injected (`now func() time.Time`) so tests can jump 31 minutes forward without sleeping. Every place that reads the time must use `s.now()`; one stray `time.Now()` makes the timeout tests flaky or wrong.

### Expired sessions pile up
`Get` deletes an expired session only when someone asks for it. Sessions that are simply abandoned stay in memory forever. A background sweeper fixes that:

```go
func (s *Store) Sweep() int {
	s.mu.Lock()
	defer s.mu.Unlock()
	now, n := s.now(), 0
	for id, sess := range s.sessions {
		if now.Sub(sess.LastSeen) > s.IdleTimeout || now.Sub(sess.CreatedAt) > s.AbsoluteTimeout {
			delete(s.sessions, id) // deleting during range is allowed in Go
			n++
		}
	}
	return n
}
```

Run it from a `time.Ticker` goroutine that stops on a context (lesson 006). Redis does this for you with a key TTL.

### Store a hash of the ID (optional hardening)
If an attacker reads your session table (a SQL injection, a leaked backup), raw IDs are ready-to-use logins. Storing `sha256(id)` as the key and keeping the raw ID only in the cookie means a table dump is useless. SHA-256 is enough here (no bcrypt needed) because the input is 256 random bits, not a guessable password.

**Drill:** add `Sweep()` to the exercise `Store` as above and a `TestStoreSweep`: create three sessions, `Get` one of them after 20 minutes, advance another 15 minutes, and assert `Sweep()` returns `2` and the active session still works.

---

## 3. Cookie attributes

### What the exercise sends
```
Set-Cookie: __Host-session=Qm9...; Path=/; HttpOnly; Secure; SameSite=Lax
```

| Attribute | Default if omitted | Notes |
|---|---|---|
| `HttpOnly` | readable by `document.cookie` | XSS is still game over (the script can make requests as the user), but it can't exfiltrate the cookie for later use |
| `Secure` | sent over HTTP too | browsers treat `http://localhost` as secure, so local dev still works |
| `SameSite` | browsers now default to `Lax` | always set it explicitly; older browsers default to `None` |
| `Path` | the directory of the request URL | `/` for a session; `Path` is not a security boundary between apps on one host |
| `Domain` | host-only (exact host) | setting `Domain=example.com` shares it with *every* subdomain; leave it unset |
| `Max-Age` / `Expires` | session cookie, dropped when the browser closes (though "restore tabs" often keeps it) | `Max-Age` in seconds, wins if both are set; `Expires` is an absolute date and depends on the client's clock |

### `SameSite` values
| Value | Sent on cross-site... | Use for |
|---|---|---|
| `Strict` | nothing, not even a top-level link click | banking, admin panels; users arriving via a link appear logged out on the first page |
| `Lax` | top-level GET navigations only | the default for session cookies |
| `None` (requires `Secure`) | everything | embedded widgets and third-party iframes; you need full CSRF protection |

"Site" means registrable domain (`a.example.com` and `b.example.com` are the *same site*), which is why `SameSite` doesn't protect you from a compromised sibling subdomain. That's what `__Host-` and CSRF tokens are for.

### Cookie prefixes
- `__Host-`: must be `Secure`, `Path=/`, no `Domain`. Locks the cookie to exactly this host.
- `__Secure-`: must be `Secure`. Weaker; allows `Domain`.

Browsers enforce them when *setting* the cookie, so a subdomain or a plain-HTTP response can't overwrite your session cookie with one the attacker chose (a fixation path).

### In Go
`http.SetCookie` adds a `Set-Cookie` header; call it before writing the body. `MaxAge: -1` emits `Max-Age=0` (delete now); `MaxAge: 0` means "not set". `r.Cookie(name)` returns `http.ErrNoCookie` if missing. Go 1.23 added `http.ParseSetCookie` and `Cookie.Partitioned` (CHIPS, for third-party cookies).

**Drill:** for a "remember me" option, add `SetSessionCookieFor(w http.ResponseWriter, id string, maxAge time.Duration)` to the exercise that sets `MaxAge: int(maxAge.Seconds())`. Test it: parse the `Set-Cookie` header with `rec.Result().Cookies()` and assert `MaxAge` is `28800` for 8 hours. Then think: should `maxAge` ever be longer than the store's `AbsoluteTimeout`?

---

## 4. Timeouts, rotation and logout

### Picking timeouts
| App | Idle | Absolute |
|---|---|---|
| banking, admin tools | 5–15 min | 4–8 h |
| typical SaaS | 30 min – 2 h | 1 day – 2 weeks |
| "remember me" | days | 30–90 days, with re-auth for sensitive actions |

The cookie's `Max-Age` is a convenience for the browser, never a security control: an attacker with a stolen cookie value ignores it. Only the server-side check counts.

### Session fixation, step by step
1. Attacker gets a valid session ID `X` (visits your site, or makes one up if your server accepts unknown IDs).
2. Attacker plants `X` in the victim's browser (a cookie set from a compromised subdomain, or an ID in a URL if your app accepts that).
3. Victim logs in. If the server attaches the user to session `X`, the attacker's browser, holding `X`, is now logged in as the victim.

Rotating on login (delete `X`, issue fresh `Y`) breaks step 3. The same applies to any privilege change: entering "sudo mode", switching organisations, becoming an admin. And never accept session IDs from URLs.

### Logout
Delete the server-side record first; then send the expiring cookie with the *same* `Name`, `Path` and `Domain` (or the browser treats it as a different cookie and keeps the old one). Return the response even if there was no session; logout should be idempotent.

"Log out everywhere" (after a password change, or from a "your devices" page) needs an index from user ID to session IDs:

```go
byUser map[string]map[string]struct{} // userID -> set of session IDs
```

Keep it in sync in `Create`, `Delete` and the expiry path. A password change should call it for every session except the current one.

**Drill:** add `func (s *Store) DeleteUser(userID string) int` to the exercise that removes every session for `userID` and returns how many it removed (a simple loop over the map is fine). Test: create two sessions for `u1` and one for `u2`, assert `DeleteUser("u1") == 2`, both `u1` IDs fail `Get` and the `u2` session still works. Bonus: add the `byUser` index and keep the test passing.

---

## 5. CSRF

### Why cookies make it possible
A page on `evil.example` contains:

```html
<form action="https://bank.example/transfer" method="POST">
  <input name="to" value="mallory"><input name="amount" value="1000">
</form>
<script>document.forms[0].submit()</script>
```

The browser sends the request with the user's `bank.example` cookies attached (unless `SameSite` stops it). The attacker can't read the response, but doesn't need to: the transfer happened. Header-based credentials (Basic auth via `fetch`, bearer tokens) aren't attached automatically, which is why they aren't CSRF-prone. Browsers do cache Basic auth credentials after a prompt, though, so a Basic-auth-protected admin page in a browser *is* exposed.

### Layered defences
| Layer | How | Covers |
|---|---|---|
| Safe methods are safe | GET, HEAD, OPTIONS never change state | makes `SameSite=Lax` meaningful |
| `SameSite=Lax`/`Strict` | cookie attribute | cross-site attacks in modern browsers |
| Origin check | for unsafe methods, reject unless `Origin` (or `Sec-Fetch-Site: same-origin`) matches you | cross-origin, including same-site subdomains |
| CSRF token | a secret the attacker's page can't read, required in a form field or header | old browsers, defence in depth |

Two token patterns:
- **Synchronizer token:** generate a random token, store it in the server-side session, render it into forms (or expose it to your JS). On each unsafe request, compare the submitted value with the session's in constant time.
- **Double-submit cookie:** set the token in a second (non-HttpOnly) cookie and require the client to echo it in a header. Stateless, but a sibling subdomain that can write cookies can forge the pair unless the cookie is `__Host-` or the token is signed (HMAC) and bound to the session.

### An Origin check
```go
func SameOrigin(allowed string) Middleware { // e.g. "https://app.example.com"
	return func(next http.Handler) http.Handler {
		return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			switch r.Method {
			case http.MethodGet, http.MethodHead, http.MethodOptions:
				next.ServeHTTP(w, r)
				return
			}
			if r.Header.Get("Sec-Fetch-Site") == "same-origin" || r.Header.Get("Origin") == allowed {
				next.ServeHTTP(w, r)
				return
			}
			http.Error(w, "cross-origin request rejected", http.StatusForbidden)
		})
	}
}
```

All modern browsers send `Origin` on cross-origin POSTs; non-browser clients (curl, other services) usually send neither header, so decide whether those should pass (they can't carry a victim's cookies anyway). Go 1.25's `http.CrossOriginProtection` packages this logic (with trusted-origin and bypass lists); when this module moves to 1.25, prefer it over hand-rolled code.

**Drill:** add `SameOrigin` to the exercise and a table test: `POST` with `Origin: https://app.example.com` passes, `POST` with `Origin: https://evil.example` gets 403, `POST` with `Sec-Fetch-Site: same-origin` and no `Origin` passes, and `GET` with the evil origin passes (GETs must be safe anyway).

---

## 6. Scaling sessions, and the road to tokens

### One instance is easy; two need a shared store
The exercise `Store` lives in one process's memory. Run two replicas behind a load balancer and a user logged in on A looks logged out on B. Options:

| Option | Trade-off |
|---|---|
| Sticky sessions at the load balancer | simple; uneven load, sessions lost when an instance restarts or scales in |
| Shared Redis / Memcached | fast, TTLs built in (`SET key value EX 1800`); one more piece of infrastructure to keep available |
| Database table | durable, easy to query ("your devices"); every request hits the DB, so cache or index carefully |

Hide the choice behind an interface so handlers don't care:

```go
type SessionStore interface {
	Create(ctx context.Context, userID string) (Session, error)
	Get(ctx context.Context, id string) (Session, bool, error)
	Delete(ctx context.Context, id string) error
}
```

Note the `context.Context` and `error`: a network store can time out or fail, and "the store is down" must not look like "not logged in" (that would log everyone out). Return 503, not 401.

### Sessions vs tokens
| | Server-side session | Signed token (lesson 015) |
|---|---|---|
| Per-request cost | store lookup | signature check, no I/O |
| Revocation | delete the record, effective immediately | hard: wait for expiry or keep a deny-list (a store again) |
| Size on the wire | ~43-byte ID | hundreds of bytes to kilobytes |
| Works across services and domains | needs shared store and cookie scope | yes, any service with the key can verify |
| Best for | browser apps on one site | APIs, mobile, service-to-service |

Many systems use both: a session cookie for the browser, short-lived tokens for internal service calls.

**Drill:** define the `SessionStore` interface above in the exercise, make `*Store` satisfy it via thin wrapper methods (or change `RequireSession` to accept the interface), and add a compile-time check `var _ SessionStore = (*storeAdapter)(nil)` (or similar). Then write a fake store whose `Get` returns an error, and a test asserting `RequireSession` answers 503, not 401.

---

## Further reading
- [OWASP Session Management Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)
- [OWASP CSRF Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)
- [RFC 7617: The 'Basic' HTTP Authentication Scheme](https://www.rfc-editor.org/rfc/rfc7617)
- [RFC 6265: HTTP State Management Mechanism (cookies)](https://www.rfc-editor.org/rfc/rfc6265)
- [MDN: Set-Cookie](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Set-Cookie)
- [web.dev: SameSite cookies explained](https://web.dev/articles/samesite-cookies-explained)
- [`crypto/subtle.ConstantTimeCompare`](https://pkg.go.dev/crypto/subtle#ConstantTimeCompare)
- [`net/http.CrossOriginProtection` (Go 1.25+)](https://pkg.go.dev/net/http#CrossOriginProtection)

Back to [the lesson](README.md).
