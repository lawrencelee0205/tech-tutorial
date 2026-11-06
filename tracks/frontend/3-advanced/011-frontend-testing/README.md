# 011 · Frontend testing

> Track: `frontend` · Level: advanced · Time: ~30 min

## Why it matters (2 min)
You've been running tests for ten lessons; now it's about writing good ones. Frontend test suites tend to fail in one of two ways: so tied to implementation details that every refactor breaks them, or so heavily mocked that they pass while the app is broken. With AI tools generating tests quickly, the scarce skill is knowing *what* to test and *where to cut* (what's real, what's faked) so the tests catch real regressions.

## Core concepts (8–10 min)

**Testing Library's guiding principle:** the closer a test is to how a person actually uses the software, the more you can trust it. So:

| Prefer | Avoid |
|---|---|
| `getByRole("button", { name: "Search" })`, `getByLabelText` | `container.querySelector(".btn-primary")`, test ids everywhere |
| `userEvent.type` / `click` (real event sequences) | calling component methods or setting state directly |
| asserting visible output: text, roles, `aria-*` state | asserting on internal state, hook calls, CSS classes |
| `findBy*` / `waitFor` for async UI | `setTimeout` sleeps in tests |

Query priority: role → label → placeholder/text → test id (last resort). If you can't find an element by role, users of assistive tech probably can't either (lesson 010).

**Mock at the network boundary, not inside your code.** Mocking your own hooks or API client makes tests pass while the wiring between them is broken. Instead, let components, hooks and the client all run for real and fake only `fetch`:

```
 component → hook → api client → fetch ─┤ fake network (this lesson) / MSW in real projects
 └──────────── real code ─────────────┘
```

Two ways to get a fake in: **inject it** (lessons 003 and 007 took `fetch` as a parameter) or **stub the global** (`vi.stubGlobal("fetch", mock.fetch)`, undone with `vi.unstubAllGlobals()`). A good network mock fails loudly on unexpected requests, records calls for assertions, and lets each test override a default handler. [Mock Service Worker (MSW)](https://mswjs.io/) is the standard tool for this; you'll build a small version to see how it works.

**What to test (a pragmatic split):**

| Layer | Tool | What |
|---|---|---|
| pure logic (reducers, validators, formatters) | plain unit tests | many small cases; cheap and fast |
| components + hooks + client together | Testing Library + network mock | user flows per feature: happy path, empty, error, loading |
| a few critical journeys in a real browser | Playwright / Cypress | login, checkout, against a real or staged backend |
| looks | visual snapshots (optional) | only if pixel regressions really hurt you |

Skip testing third-party libraries, trivial markup and implementation details. Large DOM snapshot tests are usually noise: they change on every edit and get approved without being read.

**Async without flakiness.** `await screen.findByRole(...)` retries until the element appears (or times out); `waitFor(() => expect(...))` retries an assertion. Control time with fake timers (lesson 009) and control responses with deferred promises (lesson 006) instead of real delays.

## Hands-on (10–15 min)
1. In `exercise/fetchMock.ts`, implement `createFetchMock` (`json` and `matchPath` are given).
2. Read Part 2 of `lesson.test.tsx`: integration tests for the given `UserSearch.tsx` that use your mock. Notice what they query and assert, and what they don't.

```bash
cd tracks/frontend
npx vitest run 3-advanced/011-frontend-testing
```

Done = all tests pass. Stuck for 10+ minutes? Look at `solution/`.

Bonus: at the `BONUS` comment, write a test that a second search cancels the first (make the first handler slow with a deferred promise, answer the second quickly, then release the first and check the results still show the second search). Check it fails if you delete the `abort()` line in `UserSearch.tsx`.

## Check yourself
1. A test does `expect(wrapper.find(".user-row").length).toBe(2)`. What could you write instead, and why?
2. Why is mocking your own `useUsers` hook in a component test riskier than mocking `fetch`?
3. A test passes locally but fails 1 in 20 runs in CI. It has `await new Promise(r => setTimeout(r, 100))` before the assertion. What do you change?

<details>
<summary>Answers</summary>

1. `within(screen.getByRole("list", { name: "Results" })).getAllByRole("listitem")` (or assert on the visible names). It survives CSS/class refactors and also checks the markup is accessible.
2. The mock replaces real code: the hook's URL, parsing, error handling and how the component consumes it are no longer tested, so the test passes even if they're broken. Faking only the network keeps all of your code in the test.
3. Replace the sleep with `await screen.findBy...` or `await waitFor(...)`, which waits exactly as long as needed, and/or control timing with fake timers or deferred promises.

</details>

## Go deeper (optional)
- [Testing Library: guiding principles](https://testing-library.com/docs/guiding-principles)
- [Kent C. Dodds: Common mistakes with React Testing Library](https://kentcdodds.com/blog/common-mistakes-with-react-testing-library)
- [MSW: Mock Service Worker](https://mswjs.io/docs/)
- [Vitest: Mocking](https://vitest.dev/guide/mocking)
- [Playwright: Getting started](https://playwright.dev/docs/intro)

## Next
→ [012 · Streaming AI responses in a UI](../012-streaming-ai-responses-in-a-ui/)
