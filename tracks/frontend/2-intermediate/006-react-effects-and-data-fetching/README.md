# 006 · React effects and data fetching

> Track: `frontend` · Level: intermediate · Time: ~30 min

## Why it matters (2 min)
"The profile page sometimes shows the wrong user" is a classic React bug: the user clicks Alice, then Bob, Alice's slow response arrives last and wins. Effects are where React meets the outside world (network, timers, subscriptions), and they're the part of React that AI-generated code gets wrong most often: missing cleanup, missing dependencies, infinite request loops. You need to be able to spot those in review.

## Core concepts (8–10 min)

**`useEffect` = synchronise with something outside React.** It runs *after* render, and again whenever a dependency changes. The function it returns is the **cleanup**, which runs before the next effect and on unmount:

```tsx
useEffect(() => {
  const controller = new AbortController();
  let ignore = false;
  fetchUser(userId, controller.signal).then((u) => { if (!ignore) setUser(u); });
  return () => { ignore = true; controller.abort(); };   // cleanup
}, [userId]);                                           // dependencies
```

Think of it as "start syncing with `userId`" / "stop syncing with the old `userId`", like `defer cancel()` for a context in Go.

**The race condition.** Without cleanup, every request that finishes calls `setUser`, in whatever order the network returns them. The `ignore` flag (and aborting) means only the latest request's result is used:

```
click A ── request A ──────────────────────► (late) ✗ ignored
click B ──────── request B ────► ✓ shown
```

**Model the states explicitly.** Use a discriminated union (lesson 002), not three booleans:

```ts
type FetchState<T> = { status: "idle" } | { status: "loading" } | { status: "success"; data: T } | { status: "error"; error: Error };
```

`isLoading && error && data` all being set at once is impossible by construction. Render each state: a loading indicator (`role="status"`), an error with a way out (`role="alert"` + Retry), and the data.

**Dependency pitfalls.**

| Symptom | Usual cause |
|---|---|
| Infinite request loop | an object/array/function created during render is in the deps, so it's "new" every render |
| Stale data, never refetches | a value used inside the effect is missing from the deps |
| Effect runs twice in development | React Strict Mode does mount → unmount → mount on purpose to prove your cleanup works |

`useEffectEvent` (React 19.2+) wraps a callback so the effect always sees its latest version without listing it as a dependency. This hook uses it so an inline `fetcher` arrow doesn't cause refetches.

**You might not need an effect.** Computing values from props/state (lesson 005) belongs in render, and handling a click belongs in the event handler. In real apps, data fetching usually goes through a library ([TanStack Query](https://tanstack.com/query), SWR, or your framework's loader) that adds caching, deduplication and retries; this lesson shows what those libraries handle for you.

## Hands-on (10–15 min)
In `exercise/useFetch.tsx`:

1. Implement the effect in `useFetch` (idle, loading, success/error, cleanup) and `reload`, then delete the `throw` line.
2. Render the four states in `UserCard`.

```bash
cd tracks/frontend
npx vitest run 2-intermediate/006-react-effects-and-data-fetching
```

Done = all tests pass. The race-condition test controls the order of responses with hand-resolved promises; read it to see how. Stuck for 10+ minutes? Look at `solution/`.

## Check yourself
1. A component does `useEffect(() => { fetch(url).then(r => r.json()).then(setData) }, [options])` where `options = { url }` is created during render. What happens?
2. Why keep the `ignore` flag if you already call `controller.abort()`?
3. In development your effect fires two requests on mount. Bug?

<details>
<summary>Answers</summary>

1. `options` is a new object every render, so the effect re-runs after every render; `setData` causes a render, so it loops forever. Depend on the primitive `url` instead.
2. Not every fetcher honours the signal (a library, a cache, an already-resolved promise). `ignore` guarantees a stale result is never written to state, even if the promise still resolves.
3. No: Strict Mode mounts, unmounts and remounts components in development to check that cleanup works. With correct cleanup, the first request is aborted. It doesn't happen in production.

</details>

## Go deeper (optional)
- [react.dev: Synchronizing with effects](https://react.dev/learn/synchronizing-with-effects)
- [react.dev: You might not need an effect](https://react.dev/learn/you-might-not-need-an-effect)
- [react.dev: Separating events from effects (`useEffectEvent`)](https://react.dev/learn/separating-events-from-effects)
- [react.dev: Fetching data with effects](https://react.dev/reference/react/useEffect#fetching-data-with-effects)

## Next
→ [007 · Calling your own backend](../007-calling-your-own-backend/)
