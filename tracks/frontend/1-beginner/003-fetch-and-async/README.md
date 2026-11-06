# 003 · Fetch and async

> Track: `frontend` · Level: beginner · Time: ~25 min

## Why it matters (2 min)
Almost every frontend bug report that says "it hangs" or "it showed the wrong data" is about async code: a request that never times out, an error that was swallowed, or requests made one after another when they could run in parallel. You already know these problems from backend HTTP clients; this lesson maps them onto `fetch` and promises. Deciding what to retry, what to cancel and what to show the user stays your call.

## Core concepts (8–10 min)

**Promises and async/await.** A `Promise<T>` is a value that will settle later, either fulfilled with a `T` or rejected with an error. `await` pauses the *function*, not the thread; the browser keeps handling clicks and rendering meanwhile (JavaScript has one thread and an event loop).

```ts
const a = await getJSON("/a");          // sequential: total = time(a) + time(b)
const b = await getJSON("/b");

const [a, b] = await Promise.all([      // parallel: total = max(time(a), time(b))
  getJSON("/a"), getJSON("/b"),         // both start before either is awaited
]);
```

`Promise.all` rejects as soon as one fails; `Promise.allSettled` waits for all and tells you which failed.

**`fetch` gotchas:**

| Situation | What `fetch` does |
|---|---|
| 404, 500, any HTTP status | **resolves** normally. You must check `res.ok` / `res.status` |
| DNS failure, offline, CORS blocked | rejects with `TypeError` |
| request aborted | rejects with a `DOMException` named `"AbortError"` |
| server never answers | waits forever (no default timeout) |

The body is a stream, so you read it once: `await res.json()` or `await res.text()`, not both.

**Cancellation with `AbortController`.** It's the browser's `context.Context`:

```ts
const controller = new AbortController();
fetch(url, { signal: controller.signal });
controller.abort();                       // the fetch rejects with AbortError
```

Use it for timeouts and when the user leaves a page or types a new search (lesson 006). Browsers also offer `AbortSignal.timeout(ms)` and `AbortSignal.any([...])`; here you build it by hand so you see the moving parts.

**Retries.** Retry what might succeed next time (network errors, 5xx), with exponential backoff so you don't hammer a struggling server. Never retry a 4xx (the request itself is wrong) or a user's cancellation. Only retry non-idempotent requests like `POST` if the server supports idempotency keys.

**Testable by design.** `getJSON` takes an optional `fetch` parameter. Tests pass a fake that returns `new Response(...)`, so there is no network and no global mocking.

## Hands-on (10–15 min)
In `exercise/http.ts` the error classes are given. Implement `getJSON`, `getAll`, `isRetryable` and `withRetry`.

```bash
cd tracks/frontend
npx vitest run 1-beginner/003-fetch-and-async
```

Done = all tests pass. Stuck for 10+ minutes? Look at `solution/`.

## Check yourself
1. `const res = await fetch("/api/todos/99")` and the todo doesn't exist. Does the `await` throw?
2. You load a user, their todos and their settings with three `await`s in a row, each taking 300 ms. How do you make it faster?
3. Why does `withRetry` use `return await fn()` instead of `return fn()` inside the `try`?

<details>
<summary>Answers</summary>

1. No. `fetch` resolves with `res.status === 404`; you have to check `res.ok` and throw yourself (here, `HttpError`).
2. Start all three, then `await Promise.all([...])`. Total is ~300 ms instead of ~900 ms, as long as they don't depend on each other.
3. `return fn()` hands back the promise without waiting, so a rejection happens *after* the function has left the `try` and the `catch` never sees it. `return await` keeps the rejection inside the `try`.

</details>

## Go deeper (optional)
- [MDN: Using the Fetch API](https://developer.mozilla.org/en-US/docs/Web/API/Fetch_API/Using_Fetch)
- [MDN: AbortController](https://developer.mozilla.org/en-US/docs/Web/API/AbortController)
- [MDN: Using promises](https://developer.mozilla.org/en-US/docs/Web/JavaScript/Guide/Using_promises)
- [MDN: The event loop](https://developer.mozilla.org/en-US/docs/Web/JavaScript/Event_loop)

## Next
→ [004 · Forms and validation](../004-forms-and-validation/)
