# 017 · Deep dive: OAuth 2.0 and OpenID Connect

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/` you can check with `go test -race`.

Contents:
1. [Roles, grants and tokens](#1-roles-grants-and-tokens)
2. [The authorization code flow with PKCE](#2-the-authorization-code-flow-with-pkce)
3. [OpenID Connect: discovery, ID tokens, userinfo](#3-openid-connect-discovery-id-tokens-userinfo)
4. [Validating the ID token](#4-validating-the-id-token)
5. [After login: sessions, refresh tokens, logout](#5-after-login-sessions-refresh-tokens-logout)
6. [SAML 2.0 and production libraries](#6-saml-20-and-production-libraries)

---

## 1. Roles, grants and tokens

### The problem OAuth solved
Before OAuth, an app that wanted your contacts asked for your email password and logged in as you. It got full access, forever, and you couldn't revoke it without changing your password everywhere. OAuth replaces the password with a *token*: limited in scope, limited in time, issued with your consent, and revocable at the provider.

### Grants
A *grant* is a way for the client to get a token.

| Grant | Use for | Status |
|---|---|---|
| Authorization code + PKCE | any app acting for a user (web, SPA, mobile, CLI with a browser) | the default |
| Client credentials | service-to-service, no user involved | fine |
| Refresh token | getting a new access token without the user | fine, with rotation for public clients |
| Device authorization (RFC 8628) | TVs, CLIs without a browser: "go to example.com/device and enter ABCD-1234" | fine |
| Implicit | old SPAs: token returned in the URL fragment | deprecated: tokens leak through history and `Referer`, no way to bind them |
| Resource owner password | the client collects the user's password and sends it | deprecated: it's the problem OAuth set out to solve, and it breaks MFA and SSO |

**OAuth 2.1** (still a draft, but what providers already implement) consolidates the security best practices: PKCE required for every code flow, implicit and password grants removed, exact redirect URI matching, refresh tokens sender-constrained or rotated for public clients.

### Client credentials
No user, no browser, no redirect. The service authenticates as itself and gets a token for its own permissions:

```
POST /token
Authorization: Basic base64(urlencode(client_id):urlencode(client_secret))
Content-Type: application/x-www-form-urlencoded

grant_type=client_credentials&scope=orders.read
```

Cache the token until shortly before `expires_in` runs out; fetching one per request hammers the authorization server.

### Scopes are not your permissions
`scope=calendar.read` means "the user allowed this client to read their calendar at this provider". When the provider is also *your* authorization server, scopes describe what a client app may do on the user's behalf. Whether *this user* may approve refunds is still your own authorization logic (lesson 016). A token with `scope=admin` from an IdP you don't control means nothing in your system.

**Drill:** add `func (c *Client) ClientCredentials(ctx context.Context, scopes ...string) (*TokenResponse, error)` to the exercise. It POSTs `grant_type=client_credentials` and `scope` (space-joined, omitted if empty) with Basic auth, and parses the response like `Exchange` (factor the shared request/response code into an unexported helper). Test it with an `httptest.Server` that checks the grant type, scope and Basic credentials and returns `{"access_token":"svc","token_type":"Bearer","expires_in":60}`, plus a case where the server answers 401 `{"error":"invalid_client"}` and you get a `*TokenError`.

---

## 2. The authorization code flow with PKCE

### Front channel and back channel
The authorization request and the callback travel through the browser (the *front channel*): anyone with access to the URL, logs, history or a malicious extension can see them. That's why only a short-lived, single-use **code** travels there. The tokens come back on the *back channel*, a direct HTTPS POST from your server to the token endpoint, authenticated with client credentials and the PKCE verifier.

### `state`
`state` binds the callback to the browser that started the login. Without it, an attacker can feed your callback their own code (see the README's Check yourself). It must be unguessable, single-use and stored where only that browser's request can find it. Compare it in constant time (`crypto/subtle`), and do it **before** anything else, including handling `error=`.

### PKCE in detail (RFC 7636)

```
code_verifier  = 43–128 chars from [A-Z a-z 0-9 - . _ ~]     (32 random bytes, base64url = 43)
code_challenge = BASE64URL-NOPAD(SHA256(ASCII(code_verifier)))
```

The challenge goes out in the front channel; the verifier only in the back channel. Whoever redeems the code must know the verifier, which never left your server. Always use `S256`; the `plain` method sends the verifier itself as the challenge and only exists for clients that can't hash.

PKCE also makes `state` less critical for CSRF (an injected code fails because the attacker's verifier isn't in the victim's session), but keep `state` anyway: not every provider enforces PKCE, and `state` is how you reject a bad callback before spending a network round trip.

### Where to keep state, verifier and nonce

| Option | Pros | Cons |
|---|---|---|
| HttpOnly cookie (the exercise) | stateless server, works across replicas | the value is visible to the user's own browser; in production sign or encrypt it (HMAC or AES-GCM) so it can't be tampered with |
| Server-side map or Redis keyed by `state` | verifier never leaves the server; easy to make single-use | needs shared storage across replicas, expiry, and *still* a cookie (or existing session) tying it to this browser |
| The user's existing session (lesson 014) | simplest if you already have pre-login sessions | needs a session before login |

The cookie must be `SameSite=Lax`, not `Strict`: the callback is a top-level navigation coming *from the provider's site*, and `Strict` cookies aren't sent on cross-site navigations, so every login would fail with "invalid state". Supporting several tabs logging in at once needs one cookie per `state` (for example name `oauth_login_<state>`).

### Redirect URIs
The provider must compare `redirect_uri` with the registered value **exactly**: no prefix matching, no wildcards. With prefix matching, `https://app.example/callback/../../evil` or an open redirect anywhere under the prefix lets an attacker receive codes. The token request repeats `redirect_uri` so the server can check it matches the one the code was issued for. Never build it from the request's `Host` header.

**Drill:** make the login state single-use on the server. Add a `Store` with `Put(state string, v LoginState)` and `Take(state string) (LoginState, bool)` (delete on read, expire after 10 minutes using an injectable `now func() time.Time`, guarded by a `sync.Mutex`), where `LoginState` holds the verifier and nonce. Change `Login` to keep only `state` in the cookie and the rest in the store, and `Callback` to `Take` it. Add a test that replays the same callback URL and cookie twice: the first gets the tokens, the second must get 400 without a token request.

---

## 3. OpenID Connect: discovery, ID tokens, userinfo

### What OIDC adds
OAuth answers "may this client call this API?". It was never designed to say who the user is, and early "login with OAuth" integrations that called some `/me` endpoint with any access token were vulnerable to token substitution: a malicious app passing a token issued *to itself* for the victim. OIDC fixes this with the ID token, whose `aud` is your client, and a standard set of claims.

| Piece | What it is |
|---|---|
| `openid` scope | turns an OAuth request into an OIDC request; also `profile`, `email`, `address`, `phone` |
| ID token | a JWT for the client: `iss`, `sub`, `aud`, `exp`, `iat`, `nonce`, optionally `email`, `name`, `auth_time`, `amr` |
| `userinfo` endpoint | returns claims for the access token's user; call it with the access token |
| Discovery | `GET {issuer}/.well-known/openid-configuration` |
| JWKS | `GET {jwks_uri}`: the provider's public signing keys, each with a `kid` |

### Discovery
One URL configures the whole client:

```json
{
  "issuer": "https://accounts.example.com",
  "authorization_endpoint": "https://accounts.example.com/o/oauth2/auth",
  "token_endpoint": "https://accounts.example.com/token",
  "userinfo_endpoint": "https://accounts.example.com/userinfo",
  "jwks_uri": "https://accounts.example.com/certs",
  "id_token_signing_alg_values_supported": ["RS256"],
  "code_challenge_methods_supported": ["S256"]
}
```

The `issuer` in the document must equal the URL you fetched it from (minus the well-known path), character for character. Otherwise a compromised or misconfigured document could point you at someone else's keys.

### Identifying users
The stable user identifier is the pair (`iss`, `sub`). Not `email`: emails change, get reassigned, and some providers let users set an unverified email. If you link accounts by email, require `email_verified: true` and know that the provider really controls that domain.

**Drill:** add `type ProviderMetadata struct` with `Issuer`, `AuthorizationEndpoint`, `TokenEndpoint`, `UserinfoEndpoint`, `JWKSURI` (JSON tags as in the document above) and `func Discover(ctx context.Context, issuer string) (*ProviderMetadata, error)` that fetches `strings.TrimSuffix(issuer, "/") + "/.well-known/openid-configuration"`, rejects non-200 responses, and returns an error if `Issuer` differs from `issuer`. Test it with an `httptest.Server` whose handler serves a document built from `srv.URL`, plus a case where the document claims a different issuer.

---

## 4. Validating the ID token

### The checklist (OIDC Core 3.1.3.7)
1. Split the JWT; decode the header. `alg` must be the one you expect (`RS256`, `ES256`), never `none`, never chosen by the token.
2. Find the key in the JWKS by `kid`. Unknown `kid`: refetch the JWKS once (the provider may have rotated keys), then fail. Cache the JWKS; don't fetch it on every login.
3. Verify the signature over `header.payload` (the base64url text, not the decoded JSON).
4. `iss` equals your configured issuer exactly.
5. `aud` equals or contains your `client_id`. If there are several audiences, `azp` should be your `client_id`.
6. `exp` is in the future (allow a minute of clock skew); `iat` is not absurdly old or in the future.
7. `nonce` equals the one you stored at `Login`. This defeats replay of an ID token captured elsewhere.
8. Only then read `sub`, `email` and other claims.

When you get the ID token directly from the token endpoint over TLS, as in the code flow, the spec allows relying on TLS instead of the signature. Verify it anyway: it costs microseconds, and the same code then works when the token arrives some other way.

### Access token vs ID token

| | Access token | ID token |
|---|---|---|
| Audience | the resource server (API) | your client |
| Purpose | authorize API calls | tell the client who logged in |
| Format | opaque or JWT, provider's choice | always a JWT |
| Who reads it | the API only; to the client it is opaque | the client only |
| Send to APIs? | yes, `Authorization: Bearer` | never |

**Drill:** implement `func VerifyIDToken(raw string, key *rsa.PublicKey, issuer, clientID, nonce string, now time.Time) (map[string]any, error)` for RS256 only, using what you built in lesson 015: check `alg == "RS256"`, verify with `rsa.VerifyPKCS1v15(key, crypto.SHA256, sha256(header+"."+payload), sig)`, then `iss`, `aud` (a string or an array of strings), `exp` and `nonce`. In the test, create a key with `rsa.GenerateKey(rand.Reader, 2048)`, sign a token with `rsa.SignPKCS1v15`, and add one failing case per check plus one with `alg: "none"`. Then call it from `OnLogin` in `TestFullFlow` with a fake IdP that returns a real signed ID token containing the nonce from the authorization request.

---

## 5. After login: sessions, refresh tokens, logout

### Your session, not their tokens
The provider's job ends when you know who the user is. Then:

1. Validate the ID token (section 4).
2. Look up or create the local user by (`iss`, `sub`).
3. Create your own session (lesson 014): new random session ID, `HttpOnly`, `Secure`, `SameSite=Lax` cookie, rotated at login.
4. If you need to call the provider's API later, store the access and refresh tokens **server-side**, encrypted, keyed by user. Otherwise throw them away.
5. Redirect to the page the user originally wanted (store it with `state`, and allow only relative paths to avoid an open redirect).

Putting provider tokens in `localStorage` or a JS-readable cookie means any XSS can steal them. For SPAs, the recommended pattern is a *backend for frontend* (BFF): the SPA talks to its own backend with a session cookie, and only the backend holds tokens.

### Refresh tokens
Access tokens are short-lived (minutes to an hour). A refresh token gets new ones without the user:

```
grant_type=refresh_token&refresh_token=...   (+ client auth)
```

Providers may rotate refresh tokens: each use returns a new one and invalidates the old. If an old one is used again, a good provider revokes the whole family, because it means a token was stolen. So always store the new refresh token, and serialize refreshes per user so two concurrent requests don't both use the same old token.

Ask for refresh tokens only if you need offline access (Google: `access_type=offline`; OIDC: scope `offline_access`).

### Logout
Deleting your session logs the user out of *your* app, not out of the provider: clicking "Sign in" again may log them straight back in. OIDC RP-initiated logout (`end_session_endpoint` with `id_token_hint` and `post_logout_redirect_uri`) ends the provider session too; back-channel logout lets the provider tell you when a session ends elsewhere. Revoke stored refresh tokens on logout (RFC 7009).

**Drill:** add `func (c *Client) Refresh(ctx context.Context, refreshToken string) (*TokenResponse, error)` that POSTs `grant_type=refresh_token` with client auth, reusing the helper from the section 1 drill. If the response has no `refresh_token`, return the old one in the result (providers that don't rotate omit it). Test both a rotating server (returns `rt-2`) and a non-rotating one (result still holds `rt-1`). Then write an `OnLogin` in a test that sets a `session` cookie (random ID, `HttpOnly`) and redirects 302 to `/`, and assert no provider token appears anywhere in the response headers or body.

---

## 6. SAML 2.0 and production libraries

### SAML in one page
SAML 2.0 (2005) predates OAuth and is still what many enterprises use for single sign-on, especially with Active Directory Federation Services, Okta, Entra ID (Azure AD) or Ping. If you sell B2B software, "do you support SAML SSO?" will come up.

| SAML term | Rough OIDC equivalent |
|---|---|
| Identity provider (IdP) | OpenID provider |
| Service provider (SP) | relying party / client (your app) |
| Assertion | ID token: who the user is, plus attributes, signed |
| Metadata XML | discovery document + JWKS |
| Assertion Consumer Service (ACS) URL | redirect URI |
| `RelayState` | `state` (but it is *not* a CSRF defence by itself) |

The flow: your app redirects the browser to the IdP with an `AuthnRequest`; the IdP authenticates the user and makes the browser POST a signed XML `Response` with an `Assertion` to your ACS URL. You verify the XML signature against the IdP's certificate, check `Audience`, `Recipient`, `NotOnOrAfter`, and `InResponseTo`, and then create a session.

### Why not to implement it yourself
XML signatures (XML-DSig) sign *a part* of the document, chosen by references and canonicalisation. Verifying the signature and then reading the data from a *different* element of the same document is the classic **signature wrapping** attack, and it has broken many real SAML libraries (comment injection in canonicalisation, multiple assertions, unsigned outer responses). Use a maintained library (`github.com/crewjam/saml` in Go) or, more often, an **IdP broker**: Keycloak, Auth0, WorkOS, Okta or Cognito speaks SAML to each customer's IdP and OIDC to your app. Your code then only ever implements OIDC.

### Production Go libraries
This lesson's code is for understanding. In production:

```go
conf := &oauth2.Config{ // golang.org/x/oauth2
	ClientID: id, ClientSecret: secret, RedirectURL: redirect,
	Endpoint: provider.Endpoint(), // from go-oidc discovery
	Scopes:   []string{oidc.ScopeOpenID, "email"},
}
verifier := oauth2.GenerateVerifier()
url := conf.AuthCodeURL(state, oauth2.S256ChallengeOption(verifier), oidc.Nonce(nonce))

// In the callback, after checking state:
tok, err := conf.Exchange(ctx, code, oauth2.VerifierOption(verifier))
rawID, _ := tok.Extra("id_token").(string)
idTok, err := provider.Verifier(&oidc.Config{ClientID: id}).Verify(ctx, rawID) // github.com/coreos/go-oidc/v3/oidc
if idTok.Nonce != nonce { /* reject */ }
```

`oidc.NewProvider(ctx, issuer)` does discovery and caches the JWKS with key rotation; `Verify` checks signature, `iss`, `aud` and `exp`. You still check `state` and `nonce` yourself, and you still create your own session. `conf.Client(ctx, tok)` gives an `*http.Client` that adds the access token and refreshes it automatically; `clientcredentials.Config` from `golang.org/x/oauth2/clientcredentials` does the same for service-to-service calls.

**Drill:** in a scratch module *outside* this repository (this track stays stdlib-only), rewrite `Login` and `Callback` with `golang.org/x/oauth2` and `github.com/coreos/go-oidc/v3`, and run them against a real provider: a free Auth0 or Okta developer tenant, or Keycloak in Docker (`quay.io/keycloak/keycloak start-dev`). Log the decoded ID token claims, then compare line counts with the exercise and list which checks the libraries do for you and which (`state`, `nonce`, session creation) are still yours.

---

## Further reading
- [RFC 6749: The OAuth 2.0 Authorization Framework](https://datatracker.ietf.org/doc/html/rfc6749)
- [RFC 7636: Proof Key for Code Exchange (PKCE)](https://datatracker.ietf.org/doc/html/rfc7636)
- [RFC 9700: OAuth 2.0 Security Best Current Practice](https://datatracker.ietf.org/doc/html/rfc9700)
- [The OAuth 2.1 Authorization Framework (draft)](https://datatracker.ietf.org/doc/draft-ietf-oauth-v2-1/)
- [OpenID Connect Core 1.0](https://openid.net/specs/openid-connect-core-1_0.html) and [Discovery 1.0](https://openid.net/specs/openid-connect-discovery-1_0.html)
- [OAuth 2.0 for Browser-Based Applications (draft)](https://datatracker.ietf.org/doc/draft-ietf-oauth-browser-based-apps/)
- [OWASP SAML Security Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/SAML_Security_Cheat_Sheet.html)
- [`golang.org/x/oauth2`](https://pkg.go.dev/golang.org/x/oauth2), [`github.com/coreos/go-oidc/v3/oidc`](https://pkg.go.dev/github.com/coreos/go-oidc/v3/oidc), [`github.com/crewjam/saml`](https://pkg.go.dev/github.com/crewjam/saml)

Back to [the lesson](README.md).
