# 008 · Routing

> Track: `frontend` · Level: intermediate · Time: ~25 min

## Why it matters (2 min)
Users expect URLs to work: bookmarks, shared links, the back button, opening a todo in a new tab. A single-page app breaks all of that by default, because it never loads a new page. A client-side router restores it. You'll normally use a library (React Router, TanStack Router or your framework's file-based routing), but building a tiny one shows what they do, and what your *server* must do too (serve `index.html` for unknown paths). That server config is classic end-to-end ownership.

## Core concepts (8–10 min)

**Two kinds of navigation.**

| | Full page load | Client-side navigation |
|---|---|---|
| Trigger | `<a href>` default behaviour, typing a URL, reload | `history.pushState` + re-render |
| Server sees a request? | yes, for the HTML | no (only API calls) |
| JS state | lost | kept |

**The History API.**

```ts
history.pushState(null, "", "/todos/42");   // change the URL, add a history entry, NO request, NO event
history.replaceState(null, "", "/todos");   // change the URL in place (e.g. after a redirect)
window.addEventListener("popstate", ...);   // fired on back/forward, NOT on pushState
```

So a router (1) matches `location.pathname` against route patterns, (2) intercepts clicks on internal `<a>` links and calls `pushState` instead, (3) listens to `popstate`, and (4) notifies the UI to render the matching page.

**Keep real links.** Render `<a href="/todos/42">`, not `<span onClick>`. The router only intercepts plain left-clicks; Ctrl/Cmd-click, middle-click, `target="_blank"` and external links fall through to the browser, so "open in new tab" still works.

**Params and query.** `/todos/:id` captures `id`; `?tab=notes` is UI state that belongs in the URL when it should survive reload or be shareable (filters, search terms, the selected tab).

**Connecting to React.** The router is an external store, like a WebSocket or `localStorage`. `useSyncExternalStore(subscribe, getSnapshot)` is React's hook for subscribing to one; `getSnapshot` must return the *same object* until something changes, or React re-renders forever. That's why `current()` caches its match.

**The server side.** A user who reloads `/todos/42` makes the server look for that file. Configure the server (or CDN) to fall back to `index.html` for unknown non-API paths, and keep API routes under a prefix like `/api` so they don't collide.

## Hands-on (10–15 min)
In `exercise/router.ts`, implement `matchPath`, `resolve`, `navigate`, `start` and `useRoute`. `shouldIgnoreClick` is given.

```bash
cd tracks/frontend
npx vitest run 2-intermediate/008-routing
```

Done = all tests pass. The last test renders a small React app with a nav bar; it's a good model of how you'd use this. Stuck for 10+ minutes? Look at `solution/`.

## Check yourself
1. Your SPA works when you click around but reloading `/todos/42` gives a 404. Frontend bug or server config?
2. Why doesn't `router.navigate()` get its update from the `popstate` listener?
3. When should a piece of UI state (for example a search filter) live in the URL instead of `useState`?

<details>
<summary>Answers</summary>

1. Server config. The server has no `/todos/42` file; it must serve `index.html` for client routes so the router can take over.
2. `pushState` and `replaceState` never fire `popstate`; it's only fired for back/forward. The router has to notify subscribers itself after calling them.
3. When it should survive a reload, be bookmarkable or shareable, or work with the back button. Transient state (is this dropdown open?) stays in component state.

</details>

## Go deeper (optional)
- [MDN: History API](https://developer.mozilla.org/en-US/docs/Web/API/History_API)
- [MDN: Navigation API](https://developer.mozilla.org/en-US/docs/Web/API/Navigation_API) (the newer replacement for intercepting navigations)
- [react.dev: useSyncExternalStore](https://react.dev/reference/react/useSyncExternalStore)
- [React Router: concepts](https://reactrouter.com/start/modes)

## Next
→ [009 · Web performance](../../3-advanced/009-web-performance/)
