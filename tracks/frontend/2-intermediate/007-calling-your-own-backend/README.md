# 007 · Calling your own backend

> Track: `frontend` · Level: intermediate · Time: ~30 min

## Why it matters (2 min)
This is where "end to end" happens: the todo API you built in [backend lesson 002](../../../backend/1-beginner/002-http-server-and-json-api/) meets a UI. Scattering `fetch` calls through components leads to inconsistent headers, error messages like `Unexpected token <`, and tokens copied into every call site. One small typed client gives the UI a clean contract. Deciding where tokens live and which errors users see are security and product decisions you, not a code generator, should make.

## Core concepts (8–10 min)

**One client module, typed methods.** Components call `client.create(title)`, never `fetch("/todos", ...)`. The client owns the base URL, headers, auth, JSON parsing, shape validation and error mapping:

```ts
const client = createTodoClient({ baseUrl: "/api", getToken: () => session.token, onUnauthorized: logout });
const todo = await client.create("Ship it");     // Todo, or throws ApiError
```

**Map errors to what the UI does next**, not to raw status codes:

| `ApiError.kind` | From | UI response |
|---|---|---|
| `validation` | 400, 422 | show the server's message by the field (lesson 004) |
| `unauthorized` | 401, 403 | clear session, go to login |
| `not_found` | 404 | "This todo no longer exists" |
| `server` | 5xx | generic "try again"; never show the raw body |
| `network` | `fetch` rejected | "You appear to be offline" |
| `bad_response` | 2xx with the wrong shape | log it: the frontend and backend contracts disagree |

**CORS.** The browser (not the server) blocks a page on `http://localhost:5173` from reading responses from `http://localhost:8080` unless the server opts in. Requests with `Authorization` or `Content-Type: application/json` are "non-simple", so the browser first sends an `OPTIONS` **preflight**, and your Go server must answer with headers like:

```
Access-Control-Allow-Origin: http://localhost:5173      (an explicit origin, not * if you send credentials)
Access-Control-Allow-Methods: GET, POST, DELETE
Access-Control-Allow-Headers: Authorization, Content-Type
```

A CORS failure shows up in JavaScript as a plain `TypeError: Failed to fetch` (our `network` kind); the real reason is only in the devtools console. Alternatives: serve the frontend and API from the same origin, or in development use Vite's proxy (`server.proxy: { "/api": "http://localhost:8080" }`) so the browser only ever talks to one origin.

**Where does the token live?** There is no perfect answer, only trade-offs:

| Storage | XSS can steal it? | CSRF risk? | Notes |
|---|---|---|---|
| `localStorage` + `Authorization` header | **yes**, any injected script can read it | no | simple; survives reloads |
| in-memory variable + header | harder (gone on reload) | no | pair with a refresh endpoint |
| `HttpOnly; Secure; SameSite` cookie | no, JS can't read it | yes, mitigated by `SameSite` and CSRF tokens | needs `credentials: "include"` cross-origin |

For apps you own end to end, an `HttpOnly` session cookie on the same site is usually the safest default. If you use bearer tokens, keep them short-lived. Either way, `getToken()` is called on every request so a refreshed token is picked up immediately.

## Hands-on (10–15 min)
In `exercise/todoClient.ts` (types, `ApiError`, `isTodo` and `list` are given), implement `kindForStatus`, `request`, `get`, `create` and `remove`. The tests run against an in-memory fake of the Go server; read `fakeBackend()` in `lesson.test.ts` and compare it with the real handlers.

```bash
cd tracks/frontend
npx vitest run 2-intermediate/007-calling-your-own-backend
```

Done = all tests pass. Stuck for 10+ minutes? Look at `solution/`.

Bonus (end to end): add `main.go` to the backend lesson as it suggests, add a CORS middleware (or a Vite proxy), and call `createTodoClient({ baseUrl: "http://localhost:8080" }).list()` from a page served by `npx vite`. Watch the `OPTIONS` preflight in the devtools Network tab.

## Check yourself
1. Your app works with `curl` but the browser says `TypeError: Failed to fetch`. What do you check first?
2. Why does the client call `getToken()` on every request instead of taking a token once in the constructor?
3. Why does the client validate the response shape when TypeScript already has a `Todo` type?

<details>
<summary>Answers</summary>

1. The devtools console and Network tab for a CORS error: is there an `OPTIONS` preflight, and does the response include the right `Access-Control-Allow-*` headers? `curl` doesn't enforce CORS, which is why it works there.
2. Tokens change (refresh, logout, login as someone else). Reading the current value per request avoids sending a stale token, and logging out takes effect immediately.
3. Types are erased at runtime; `res.json()` returns whatever the server sent. Validating at the boundary turns a contract mismatch into a clear `bad_response` error instead of `undefined` errors deep inside components.

</details>

## Go deeper (optional)
- [MDN: Cross-Origin Resource Sharing (CORS)](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/CORS)
- [MDN: Using HTTP cookies (`HttpOnly`, `SameSite`)](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Cookies)
- [OWASP: HTML5 security cheat sheet, local storage](https://cheatsheetseries.owasp.org/cheatsheets/HTML5_Security_Cheat_Sheet.html#local-storage)
- [Vite: server.proxy](https://vite.dev/config/server-options.html#server-proxy)

## Next
→ [008 · Routing](../008-routing/)
