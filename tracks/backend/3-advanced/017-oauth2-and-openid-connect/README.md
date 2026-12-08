# 017 · OAuth 2.0 and OpenID Connect

> Track: `backend` · Level: advanced · Time: ~30 min

## Why it matters (2 min)
"Sign in with Google", "Connect your GitHub account", one company login for every internal tool: all of these let an app act for a user without ever seeing the user's password. The protocols are OAuth 2.0 (delegated access) and OpenID Connect (login on top of it). The flows are short, but almost every step exists to stop a specific attack, and skipping one (no `state`, a loose redirect URI, an unchecked ID token) leaves a hole that a working demo hides. Knowing *why* each parameter is there is what lets you review a login integration, whoever or whatever wrote it.

## Core concepts (8–10 min)

**Four roles.**

| Role | Example |
|---|---|
| Resource owner | the user |
| Client | your app, which wants to act for the user |
| Authorization server | Google, GitHub, Okta, Keycloak: logs the user in, asks for consent, issues tokens |
| Resource server | the API the token is for (Google Calendar API, your own API) |

**OAuth is authorization, OIDC adds authentication.** OAuth gives the client an *access token*: "the bearer may read this user's calendar". It says nothing reliable about who the user is. OpenID Connect adds the `openid` scope, an **ID token** (a signed JWT, lesson 015, with `iss`, `sub`, `aud`, `exp`, `nonce`), a `userinfo` endpoint, and discovery: `https://issuer/.well-known/openid-configuration` lists the endpoints and the `jwks_uri` with the signing keys.

**Authorization code flow with PKCE** (the one flow to use for user logins):

```
Browser                      Your app (client)                  Authorization server
   │  GET /login                    │                                     │
   │───────────────────────────────►│ make state, nonce, verifier         │
   │                                │ store them (cookie), challenge =    │
   │                                │   BASE64URL(SHA256(verifier))       │
   │◄── 302 /authorize?response_type=code&client_id&redirect_uri          │
   │        &scope=openid email&state&nonce&code_challenge&method=S256 ───│
   │──────────────────────────────────────────────────────────────────────►│
   │                     user logs in and consents                        │
   │◄── 302 redirect_uri?code=abc&state=... ──────────────────────────────│
   │  GET /callback?code&state      │                                     │
   │───────────────────────────────►│ state == cookie state? else 400     │
   │                                │ POST /token (back channel)          │
   │                                │  grant_type=authorization_code      │
   │                                │  code, redirect_uri, code_verifier, │
   │                                │  client auth ──────────────────────►│ SHA256(verifier)
   │                                │◄── {access_token, id_token, ...} ───│   == challenge?
   │                                │ validate ID token, create session   │
   │◄── 302 /, Set-Cookie: session ─│                                     │
```

| Parameter | Stops |
|---|---|
| `state` | CSRF on the callback: an attacker logging *you* into *their* account |
| `nonce` | replay of an old or stolen ID token |
| PKCE (`code_verifier` 43–128 chars, `code_challenge` S256) | a stolen authorization code being redeemed by someone else |
| exact `redirect_uri` match | the provider sending codes to an attacker's URL |

**Confidential vs public clients.** A server-side app can keep a `client_secret` and authenticates at the token endpoint (here with HTTP Basic). An SPA or mobile app cannot keep a secret, so it's a *public* client and PKCE is its only protection. Use PKCE for both.

**Validate the ID token** before trusting it: signature with a key from the JWKS (matching `kid`, expected `alg`), `iss` equals the issuer exactly, `aud` contains your `client_id`, `exp` is in the future, `nonce` equals the one you sent.

**Rules of thumb:**
- Access tokens go to APIs; ID tokens are for your client only. Never send an ID token as an API credential.
- Scopes are what the *user* allowed your app to do at the provider, not your own permissions. Your roles and policies (lesson 016) live in your database, keyed by `iss` + `sub`.
- After login, create *your own* session (lesson 014). Keep provider tokens server-side, if at all; never in `localStorage`.
- Service-to-service with no user: the **client credentials** grant. **Implicit** and **password** grants are deprecated and gone in OAuth 2.1, which makes PKCE mandatory.
- Enterprise customers often require **SAML 2.0**: signed XML assertions between an identity provider (IdP) and your service provider (SP). Use a library or an IdP broker; never parse and verify XML signatures yourself.

## Hands-on (10–15 min)
In `exercise/oauth.go`, implement `Challenge` and `NewPKCE`, `Client.AuthCodeURL`, `Client.Login` (state, verifier and nonce in a short-lived HttpOnly cookie, then 302), `Client.Callback` (state check, `access_denied`, code exchange, `OnLogin`) and `Client.Exchange` (the token request). The tests run a fake authorization server that verifies your PKCE verifier, redirect URI and client credentials.

```bash
cd tracks/backend
go test -race ./3-advanced/017-oauth2-and-openid-connect/exercise/
```

Done = `ok`. Stuck for 10+ minutes? Look at `solution/`. ID token validation is left for the deep dive drills, and in production you'd use `golang.org/x/oauth2` and `github.com/coreos/go-oidc`.

## Check yourself
1. Your callback skips the `state` check. Describe an attack.
2. A web app's backend has a client secret. Why use PKCE anyway?
3. A frontend sends the ID token to your API as a Bearer token, and your API checks its signature. What's wrong with that?

<details>
<summary>Answers</summary>

1. Login CSRF. The attacker starts a login with their own account, stops before the callback, and gets the victim's browser to open `/callback?code=<attacker's code>` (a link, an image tag). Your app exchanges the code and logs the victim into the attacker's account, where anything they save (cards, documents) is visible to the attacker. `state` bound to the victim's browser makes that callback fail.
2. PKCE ties the code to the browser session that started the login. A code that leaks (logs, `Referer`, a malicious browser extension, a misconfigured proxy) is useless without the verifier, and it also stops code injection attacks where the attacker plants a stolen code in their own session. OAuth 2.1 requires it for all clients.
3. An ID token's audience is the *client*, not your API: it proves a login happened, not that the API may be called, and it carries no scopes. Any other app at the same provider could get an ID token for that user (with a different `aud`) and replay it if the API doesn't check `aud` correctly. APIs should accept access tokens issued for them (with `aud` set to the API) and check scopes.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (roles and grants, the code flow with PKCE, OpenID Connect, ID token validation, after login, SAML and production libraries), each with a drill
- [RFC 6749: OAuth 2.0](https://datatracker.ietf.org/doc/html/rfc6749) and [RFC 7636: PKCE](https://datatracker.ietf.org/doc/html/rfc7636)
- [OAuth 2.0 Security Best Current Practice (RFC 9700)](https://datatracker.ietf.org/doc/html/rfc9700)
- [OpenID Connect Core 1.0](https://openid.net/specs/openid-connect-core-1_0.html)
- [`golang.org/x/oauth2`](https://pkg.go.dev/golang.org/x/oauth2) and [`github.com/coreos/go-oidc`](https://pkg.go.dev/github.com/coreos/go-oidc/v3/oidc)

## Next
→ [018 · Web Security: HTTPS, CORS, CSP and OWASP](../018-web-security-https-cors-csp-owasp/)
