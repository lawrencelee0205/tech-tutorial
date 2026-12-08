# 015 · Deep dive: Token Auth and JWT

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/` you can check with `go test -race`.

Contents:
1. [Bearer tokens: opaque vs self-contained](#1-bearer-tokens-opaque-vs-self-contained)
2. [JWT anatomy](#2-jwt-anatomy)
3. [Verifying a token, step by step](#3-verifying-a-token-step-by-step)
4. [Algorithms, keys and rotation](#4-algorithms-keys-and-rotation)
5. [The classic attacks](#5-the-classic-attacks)
6. [Lifetimes, refresh tokens and revocation](#6-lifetimes-refresh-tokens-and-revocation)

---

## 1. Bearer tokens: opaque vs self-contained

### The header
[RFC 6750](https://www.rfc-editor.org/rfc/rfc6750) defines `Authorization: Bearer <token>`. "Bearer" means possession is enough: no proof of who is presenting it. The scheme name is case-insensitive; the token itself is not. On failure the server answers `401` with a `WWW-Authenticate` header that tells the client which scheme to use:

```
WWW-Authenticate: Bearer realm="api"                          (no credentials sent)
WWW-Authenticate: Bearer realm="api", error="invalid_token"   (bad, expired or revoked)
```

`401` means "who are you?". `403` means "I know who you are, and no" (that is lesson 016).

### Opaque tokens
A random string with no meaning, mapped to a user on the server:

```go
func newToken() string {
	b := make([]byte, 32)
	_, _ = rand.Read(b) // crypto/rand
	return base64.RawURLEncoding.EncodeToString(b)
}
```

Store a SHA-256 *hash* of the token (a DB leak then doesn't leak usable tokens), with user ID, expiry and scopes. Verification is a lookup, revocation is a delete. This is a session (lesson 014) carried in a header instead of a cookie. GitHub personal access tokens and most API keys work this way.

### Self-contained tokens
A JWT carries the user ID, expiry and roles, signed by the issuer. Any service holding the key verifies it with no network call. You trade revocation for that: the token is valid until `exp`, whatever happens on the server.

| Question | If yes, lean towards |
|---|---|
| One app, one database, need instant logout? | opaque |
| Many services or third parties verifying tokens? | JWT (asymmetric) |
| Token passes through systems you don't control? | opaque (nothing to read) or short JWT |

Never put tokens in URLs: they end up in access logs, browser history and `Referer` headers.

**Drill:** add `func NewOpaqueToken() (token, hash string)` to `exercise/jwt.go` that returns 32 random bytes from `crypto/rand` encoded with `b64`, and the hex SHA-256 of the token. Test that two calls return different tokens, the token is 43 characters with no `=`, and `hash` equals `hex.EncodeToString(sha256.Sum256(...))` of the token (slice the array with `[:]`).

---

## 2. JWT anatomy

### Three segments
```
base64url(header) . base64url(payload) . base64url(signature)
```

The signature covers the first two segments *as encoded text* ("signing input"), not the decoded JSON. That's why the verifier works on `parts[0]+"."+parts[1]` and never re-encodes anything: JSON re-serialisation can change key order or whitespace and break the signature.

### base64url without padding
`base64.RawURLEncoding` uses `-` and `_` instead of `+` and `/` (URL-safe) and drops the `=` padding. `StdEncoding` or `URLEncoding` (with padding) produce tokens other libraries reject. Decoding with `RawURLEncoding` also rejects padded input, which the `padded sig` case in `TestMalformed` relies on.

### Claims
| Claim | Meaning | Check |
|---|---|---|
| `iss` | issuer, e.g. `https://auth.example.com` | equals the issuer you trust |
| `sub` | subject, usually a stable user ID (not an email, which changes) | identifies the user |
| `aud` | audience, the API the token is for | equals *your* service |
| `exp` | expiry, Unix seconds | now < exp (+ leeway) |
| `nbf` | not before | now >= nbf (- leeway) |
| `iat` | issued at | optional: reject tokens issued before a password change |
| `jti` | unique token ID | denylist lookups (section 6) |

Per RFC 7519, `aud` may be a string *or* an array of strings. The exercise only accepts a string, so a token with `"aud":["a","b"]` fails with `ErrMalformed`. Real libraries handle both.

### Signed, not encrypted
Paste any JWT into a base64 decoder and you can read the payload. Never put passwords, API keys, card numbers or more personal data than needed in it. Even a user's email address ends up in every proxy log and browser devtools panel. If you truly need confidentiality, JWE ([RFC 7516](https://www.rfc-editor.org/rfc/rfc7516)) encrypts the payload, but an opaque token is usually simpler.

**Drill:** add `func Decode(token string) (Claims, error)` that decodes the payload *without* verifying (for logging or debugging), and a test that `Decode` succeeds on a token signed with a key the test doesn't know. Add a doc comment in capitals saying never to authorise with it. Then check `golang-jwt`'s `ParseUnverified` docs: same idea, same warning.

---

## 3. Verifying a token, step by step

### Order matters
```
split (3 parts) → header: alg == HS256 → signature (hmac.Equal) → decode payload → exp/nbf → iss/aud
```

- **Header first, but only to reject.** The header is read to check it agrees with what the server expects. It never *chooses* anything.
- **Signature before payload.** Until the signature checks out, the payload is attacker-controlled bytes. Parsing it first widens your attack surface (JSON parser bugs, huge inputs) and invites code that "peeks" at `sub` before verifying. `TestSignatureCheckedBeforePayload` checks this.
- **Constant-time compare.** `hmac.Equal` (a wrapper around `subtle.ConstantTimeCompare`) does not exit early, so timing reveals nothing about how close a forged signature is.

### Clock skew
The issuer's clock and yours differ by a few seconds, sometimes more. Without leeway, a token issued "now" by a server 2 s ahead fails `nbf` on yours. A leeway of 30-60 s is typical; more than a few minutes quietly extends every token's life.

The exercise requires `exp`. A token with no expiry never stops working, which is almost never what you want; `golang-jwt` v5 makes this opt-in with `jwt.WithExpirationRequired()`.

### Errors: specific inside, vague outside
The verifier returns precise sentinel errors so you can log and count them (a spike in `ErrBadSignature` is an attack or a key mix-up). The middleware sends the client only `invalid_token`: telling an attacker *which* check failed helps them.

### Size limits
A JWT is user input. Cap the `Authorization` header (Go's server default `MaxHeaderBytes` is 1 MB, which is generous) or reject tokens over a few KB before decoding.

**Drill:** add an `ErrTooLarge` sentinel and make `Verify` reject tokens longer than 4096 bytes before splitting. Add a test with `strings.Repeat("a", 5000)` expecting `ErrTooLarge`. Then add `Typ` checking to your test: a header `{"alg":"HS256","typ":"at+jwt"}` signed with `testKey` (use `handMade`) must fail; decide whether `ErrMalformed` or a new error is the better answer.

---

## 4. Algorithms, keys and rotation

### Symmetric: HS256
One secret signs and verifies. Simple and fast, but every service that can verify can also mint tokens for any user. Fine inside one service or a tightly controlled pair; risky across teams.

The key must be random and at least 32 bytes (the size of the SHA-256 output). Generate it once with `crypto/rand`, store it in a secret manager, never in the repo. A human-chosen secret like `secret` or `changeme` can be brute-forced offline from a single token with tools like hashcat; no server contact needed. That's why the exercise rejects short keys with `ErrWeakKey`.

### Asymmetric: RS256, ES256, EdDSA
| Alg | Key | Signature size | Notes |
|---|---|---|---|
| RS256 | RSA 2048+ bits | 256 bytes | most widely supported |
| ES256 | ECDSA P-256 | 64 bytes | smaller, fast |
| EdDSA | Ed25519 | 64 bytes | simple, deterministic, `crypto/ed25519` in stdlib |

Only the issuer holds the private key. Services verify with the public key, so a compromised API cannot mint tokens.

### JWKS and `kid`
Issuers publish public keys as a JSON Web Key Set, usually at `/.well-known/jwks.json` (found via OIDC discovery). Each key has a `kid`; each token's header names the `kid` it was signed with. Rotation then works without downtime:

1. Publish the new key in JWKS alongside the old one.
2. Wait for verifiers' caches to refresh, then start signing with the new key.
3. Remove the old key after the longest token lifetime has passed.

`kid` only selects among keys *you already trust*. Never fetch a key from a URL in the token (`jku`, `x5u`) without an allow-list, and look up `kid` in a map, never in a SQL query or file path built from it.

**Drill:** support rotation for HS256: change `Verifier` to have `Keys map[string][]byte`, add a `kid` field to the header struct in `Verify`, and look up the key by `kid` (unknown `kid` returns `ErrBadSignature`). Add `SignWithKID(c, kid, key)` that writes `{"alg":"HS256","kid":"<kid>","typ":"JWT"}`. Test that tokens signed with `k1` and `k2` both verify while both keys are in the map, and that a `k1` token fails once `k1` is removed. Keep `Sign` and the known vector unchanged.

---

## 5. The classic attacks

### `alg: none`
RFC 7519 defines "unsecured JWTs" with `alg: none` and an empty signature. Early libraries had an API like `verify(token, key)` that read `alg` from the header, saw `none`, and returned success. Attackers just edited the payload and set `alg` to `none`.

### Algorithm confusion
A server expects RS256 and calls `verify(token, publicKeyPEM)`. The attacker sends `alg: HS256` and signs with HMAC using the public key bytes as the secret. The library, trusting the header, runs HMAC with the "key" it was given, and the signature matches. The public key is public, so anyone can forge tokens.

### The fix for both
The verifier, not the token, decides the algorithm, and a key is bound to exactly one algorithm. In this exercise: `header.Alg != "HS256"` returns `ErrUnsupportedAlg`. With `golang-jwt`:

```go
tok, err := jwt.ParseWithClaims(raw, &claims, keyFunc,
	jwt.WithValidMethods([]string{"EdDSA"}),
	jwt.WithIssuer("https://auth.example.com"),
	jwt.WithAudience("orders-api"),
	jwt.WithLeeway(30*time.Second),
	jwt.WithExpirationRequired(),
)
```

and inside `keyFunc`, check `t.Method` again before returning a key.

### Other recurring mistakes
| Mistake | Consequence |
|---|---|
| decoding without verifying (`ParseUnverified`, "just read the sub") | anyone can be anyone |
| no `aud` check | a token for service A works on service B |
| weak HS256 secret | offline brute force, then forge anything |
| tokens in `localStorage` | any XSS steals them; prefer an `HttpOnly; Secure; SameSite` cookie (and handle CSRF) |
| secrets or PII in the payload | readable by anyone who sees the token |
| long-lived tokens with no revocation | a leaked token works for days |

**Drill:** add a `TestAlgPinned` case named `"HS512"`: build a token whose header says `{"alg":"HS512","typ":"JWT"}` but whose signature is a *valid HS256* HMAC over the signing input (`handMade` does exactly that). It must fail with `ErrUnsupportedAlg`. Then add a case with header `{"alg":"HS256","alg":"none"}` (a duplicate key): see what `encoding/json` does with duplicates (last one wins) and confirm your verifier still rejects it.

---

## 6. Lifetimes, refresh tokens and revocation

### Access + refresh
| | Access token | Refresh token |
|---|---|---|
| Lifetime | 5-15 min | days to weeks |
| Sent to | every API call | only the auth server's `/token` endpoint |
| Format | JWT (verified locally) | opaque, hashed in a DB |
| Revocable | not instantly | yes, delete the row |

A stolen access token is useful for minutes. The refresh token is the valuable one, so it is checked against server state on every use.

### Rotation and reuse detection
Every refresh returns a *new* refresh token and invalidates the old one. Keep a `family_id` across rotations. If an already-used refresh token is presented again, either the user or an attacker has a copy, and you can't tell which, so revoke the whole family and force a fresh login. ([OAuth 2.0 Security BCP](https://datatracker.ietf.org/doc/html/rfc9700) recommends this for public clients.)

### Revoking access tokens before `exp`
| Option | Cost | Revokes |
|---|---|---|
| Short TTL only | none | after at most one TTL |
| `jti` denylist (Redis, entry expires at `exp`) | one lookup per request, but the set stays small | one token |
| Token version per user (`ver` claim vs `users.token_version`) | one lookup per request (cacheable) | all of a user's tokens, e.g. on password change or "log out everywhere" |

Both lookups bring state back, which is fine: verifying is still cheap, and you only need it where revocation matters.

### Storage in browsers
For a browser SPA, the safest setup is often a backend-for-frontend: the browser holds only an `HttpOnly; Secure; SameSite=Lax` session cookie, and the server holds the tokens. If tokens must live in the browser, keep the access token in memory and the refresh token in an `HttpOnly` cookie scoped to the refresh path.

**Drill:** add `Version int` (`json:"ver,omitempty"`) to `Claims` and a `CurrentVersion func(sub string) (int, error)` field to `Verifier`. When it is non-nil, `Verify` calls it after the signature and time checks, and returns a new `ErrRevoked` if the token's version is lower. Test with a map-backed function: a `ver: 1` token passes while the user is at version 1 and fails with `ErrRevoked` after you bump the map to 2. Confirm the known-vector test still passes (`omitempty` keeps the payload unchanged).

---

## Further reading
- [RFC 7519: JSON Web Token](https://www.rfc-editor.org/rfc/rfc7519)
- [RFC 7515: JSON Web Signature](https://www.rfc-editor.org/rfc/rfc7515)
- [RFC 8725: JWT Best Current Practices](https://www.rfc-editor.org/rfc/rfc8725)
- [RFC 6750: Bearer Token Usage](https://www.rfc-editor.org/rfc/rfc6750)
- [RFC 9700: OAuth 2.0 Security Best Current Practice](https://datatracker.ietf.org/doc/html/rfc9700)
- [OWASP JWT Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/JSON_Web_Token_for_Java_Cheat_Sheet.html)
- [`github.com/golang-jwt/jwt/v5`](https://pkg.go.dev/github.com/golang-jwt/jwt/v5)
- [`crypto/hmac`](https://pkg.go.dev/crypto/hmac)

Back to [the lesson](README.md).
