# 015 · Token Auth and JWT

> Track: `backend` · Level: intermediate · Time: ~25 min

## Why it matters (2 min)
Sessions (lesson 014) keep state on the server. Tokens move it to the client: mobile apps, SPAs on another domain and service-to-service calls send `Authorization: Bearer <token>` on every request. JWTs make this stateless, which is why they are everywhere, and also why they are a favourite source of real breaches: servers that accept `alg: none`, trust the algorithm in the header, use `secret` as the key, or can't log a stolen token out. A library can parse a JWT for you; deciding what to check, how long tokens live and how to revoke them is a design call.

## Core concepts (8–10 min)

**Bearer tokens.** Whoever holds the token is the user, like cash. So: HTTPS only, short lifetimes, never in URLs or logs. Two kinds:

| | Opaque token | JWT (self-contained) |
|---|---|---|
| Looks like | random string, e.g. 32 bytes from `crypto/rand` | `header.payload.signature` |
| Verify by | lookup in DB / Redis | checking the signature locally |
| Revoke | delete the row, instant | hard: valid until `exp` unless you add state back |
| Good for | first-party apps, anything needing instant logout | many services verifying without calling the issuer |

**JWT structure.** Three base64url segments (no `=` padding), joined by dots. It is *signed, not encrypted*: anyone can decode the payload, so no secrets or PII in it (JWE is the encrypted variant, rarely needed).

```
eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9 . eyJzdWIiOiJ1c2VyLTQyIiwiZXhwIjoxNzY3MjI2NTAwfQ . <sig>
{"alg":"HS256","typ":"JWT"}            {"sub":"user-42","exp":1767226500}           HMAC-SHA256(key, "hdr.payload")
```

Registered claims: `iss` (who issued it), `sub` (who it's about), `aud` (who it's for), `exp` / `nbf` / `iat` (expiry, not-before, issued-at, Unix seconds), `jti` (unique ID, for revocation).

**Algorithms.** `HS256` uses one shared secret to sign and verify, so every verifier can also mint tokens. `RS256`, `ES256` and `EdDSA` are asymmetric: the issuer signs with a private key, services verify with the public key, usually fetched from a JWKS endpoint and selected by the header's `kid`, which makes key rotation possible.

**The rule that prevents the classic attacks: the server pins the algorithm; the header never chooses it.**
- `alg: none` with an empty signature: a naive verifier "verifies" it.
- Algorithm confusion: the server expects RS256, the attacker sends `alg: HS256` signed with the server's *public* key as the HMAC secret. A verifier that picks the algorithm from the header accepts it.

**Verification checklist:** signature first (constant-time compare), then `exp` and `nbf` with a small leeway for clock skew (30-60 s), then `iss` and `aud`. Only then trust `sub` and roles.

**Lifetimes and revocation.** Short-lived access token (5-15 min) plus a long-lived, opaque, *rotating* refresh token stored server-side; if an old refresh token is reused, revoke the whole family. For faster revocation: a `jti` denylist until `exp`, or a per-user token version checked on each request.

**In browsers**, prefer an `HttpOnly; Secure; SameSite` cookie over `localStorage`: any XSS can read `localStorage`.

Production: use a vetted library such as [`github.com/golang-jwt/jwt/v5`](https://pkg.go.dev/github.com/golang-jwt/jwt/v5) with `jwt.WithValidMethods`. The exercise hand-rolls HS256 with the stdlib so you see every check.

## Hands-on (10–15 min)
Implement `Sign`, `Verifier.Verify`, `ClaimsFrom` and the `Bearer` middleware in `exercise/jwt.go` using `crypto/hmac`, `crypto/sha256` and `base64.RawURLEncoding`. The tests include a fixed vector, a tampered payload, `alg: none`, algorithm confusion, clock skew and malformed input.

```bash
cd tracks/backend
go test -race ./2-intermediate/015-token-auth-and-jwt/exercise/
```

Done = `ok`. Stuck for 10+ minutes? Look at `solution/`. Then decode the fixed token from the test with `echo <payload> | base64 -d` (add `=` padding if needed) and notice you didn't need a key.

## Check yourself
1. Why must the verifier ignore the `alg` in the header when choosing how to verify?
2. A user's laptop is stolen. With 1-hour JWT access tokens and no server state, how long can the thief call your API? What would you add?
3. Why compare signatures with `hmac.Equal` and not `bytes.Equal`?

<details>
<summary>Answers</summary>

1. The header is attacker-controlled. Letting it choose means `alg: none` skips verification, and `alg: HS256` on an RS256 system makes the verifier use the public key (which everyone has) as an HMAC secret. The server knows which algorithm and key it expects; it should reject anything else.
2. Up to an hour after the theft, for every access token already issued, and longer if refresh tokens keep working. Shorten access tokens, keep refresh tokens server-side so you can revoke them, and for instant cutoff check a per-user token version or a `jti` denylist on each request.
3. `bytes.Equal` returns at the first differing byte, so response timing leaks how many leading bytes of a forged signature are correct, which lets an attacker guess it byte by byte. `hmac.Equal` takes the same time regardless of where the bytes differ.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (bearer and opaque tokens, JWT anatomy, verification, algorithms and keys, attacks, refresh and revocation), each with a drill
- [RFC 7519: JSON Web Token](https://www.rfc-editor.org/rfc/rfc7519)
- [RFC 8725: JWT Best Current Practices](https://www.rfc-editor.org/rfc/rfc8725)
- [OWASP JWT Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/JSON_Web_Token_for_Java_Cheat_Sheet.html)
- [`golang-jwt/jwt/v5`](https://pkg.go.dev/github.com/golang-jwt/jwt/v5)
- [jwt.io debugger](https://jwt.io/) (never paste production tokens into it)

## Next
→ [016 · Authorization: RBAC and Ownership](../016-authorization-rbac-and-ownership/)
