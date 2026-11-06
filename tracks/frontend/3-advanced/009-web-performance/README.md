# 009 · Web performance

> Track: `frontend` · Level: advanced · Time: ~30 min

## Why it matters (2 min)
Slow frontends cost conversions and make internal tools miserable, and the cause is rarely where people guess. Backend instincts carry over well: measure first, find the bottleneck, then fix the specific thing (too many bytes, too much work per keystroke, too many DOM nodes). An AI tool can write `useMemo` everywhere; deciding what is actually slow, and whether a fix is worth its complexity, takes measurement and judgment.

## Core concepts (8–10 min)

**What users feel: Core Web Vitals** (measured at the 75th percentile of real page loads):

| Metric | Measures | Good | Usual culprits |
|---|---|---|---|
| **LCP**, Largest Contentful Paint | when the main content appears | ≤ 2.5 s | big JS bundles blocking render, slow API/TTFB, unoptimized hero images |
| **INP**, Interaction to Next Paint | delay from click/keypress to the next frame | ≤ 200 ms | long tasks on the main thread: heavy renders, huge lists, sync work in handlers |
| **CLS**, Cumulative Layout Shift | content jumping around | ≤ 0.1 | images without width/height, late-loading banners, fonts swapping |

Measure with the devtools Performance panel and Lighthouse locally, and with real-user monitoring (the `web-vitals` library) in production.

**Ship less JavaScript.** Every KB must be downloaded, parsed and executed before the page is interactive. Check what's in the bundle (`npx vite build` prints sizes; `rollup-plugin-visualizer` shows a treemap), replace heavy dependencies, and **code-split** routes and rarely used features with `import()` / `React.lazy` so they load on demand.

**Do less work per event.**

```
keystrokes:  r  e  a  c  t . . . . . (300ms)          debounce -> 1 call, after the pause:   "react"
scroll:      ||||||||||||||||||||||||||||||||||||     throttle -> at most every 100ms:   |    |    |    |
```

- **Debounce** search-as-you-type and autosave: act once the user pauses.
- **Throttle** scroll, resize and mousemove handlers: act regularly, but not 120 times a second.

**Avoid repeated work in React.** A parent re-render re-renders all its children. `useMemo` caches an expensive computation until its inputs change; `React.memo` skips re-rendering a child whose props are unchanged. Both compare by reference (`Object.is`), which is why lesson 005's immutable updates matter, and why a new `{}` or `() => {}` prop on every render defeats them. The [React Compiler](https://react.dev/learn/react-compiler) can add this memoization automatically. Profile with the React DevTools Profiler before adding memoization by hand.

**Virtualize long lists.** 10,000 rows means 10,000+ DOM nodes to create, style and lay out. Only ~10 are visible. Virtualization renders just those (plus a few "overscan" rows), inside a spacer with the full height so the scrollbar still looks right:

```
start = floor(scrollTop / rowHeight) - overscan
end   = ceil((scrollTop + viewportHeight) / rowHeight) + overscan      (clamped to [0, count])
render rows[start..end) shifted down by start * rowHeight
```

Libraries like TanStack Virtual handle variable row heights; the math is the same idea.

## Hands-on (10–15 min)
In `exercise/perf.tsx`, implement `debounce`, `throttle`, `memoizeOne` and `visibleRange`. `VirtualList` is given and uses your `visibleRange`.

```bash
cd tracks/frontend
npx vitest run 3-advanced/009-web-performance
```

Done = all tests pass. The tests use `vi.useFakeTimers()` to control time; see how `advanceTimersByTime` makes timing code deterministic. Stuck for 10+ minutes? Look at `solution/`.

## Check yourself
1. A search box sends a request on every keystroke. Debounce or throttle, and why?
2. You wrapped a child in `React.memo` but it still re-renders on every parent render. What's a likely cause?
3. A table of 5,000 rows makes typing in a filter box laggy. Which Core Web Vital is suffering and what are two fixes?

<details>
<summary>Answers</summary>

1. Debounce: you only care about the final query after the user pauses. Throttling would still send requests for half-typed words. Also cancel stale requests (lesson 006) so an old response can't win.
2. A prop that's a new object, array or inline function on every render, so the shallow comparison always sees a change. Memoize that prop (`useMemo`/`useCallback`) or pass primitives.
3. INP: each keystroke triggers a long render. Fix by virtualizing the table, debouncing the filter, and/or marking the filtered list update as non-urgent with `useDeferredValue`.

</details>

## Go deeper (optional)
- [web.dev: Web Vitals](https://web.dev/articles/vitals)
- [web.dev: Optimize INP](https://web.dev/articles/optimize-inp)
- [react.dev: useMemo](https://react.dev/reference/react/useMemo) and [memo](https://react.dev/reference/react/memo)
- [react.dev: useDeferredValue](https://react.dev/reference/react/useDeferredValue)
- [MDN: Lazy loading](https://developer.mozilla.org/en-US/docs/Web/Performance/Guides/Lazy_loading)

## Next
→ [010 · Accessibility](../010-accessibility/)
