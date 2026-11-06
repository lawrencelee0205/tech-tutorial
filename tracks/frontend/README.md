# Frontend track (TypeScript)

**Goal:** be able to build a usable UI for your own backends and AI features: the DOM, TypeScript, React, then performance, accessibility and streaming.

As a backend engineer, the aim isn't pixel-perfect design. It's being able to own a feature end to end.

## Setup

Requires Node.js 22.12+ (Vitest 5 and Vite 8 need it).

```bash
cd tracks/frontend
npm install
```

Tooling: [Vitest](https://vitest.dev/) with [jsdom](https://github.com/jsdom/jsdom) (a DOM in Node, no browser needed), React 19, and [Testing Library](https://testing-library.com/) for component tests. No router or data-fetching libraries: the lessons build small versions so you see how they work.

## Running a lesson

Every lesson folder looks like this:

```
2-intermediate/005-react-components-and-state/
├── README.md          the lesson
├── exercise/          your work: same files as solution/, with TODOs
├── solution/          reference implementation
└── lesson.test.tsx    one test file, runs against exercise/ or solution/
```

The test imports the target dynamically, using the helper in [`load.ts`](load.ts). It's typed against `solution/`, so the exercise must keep the same exports:

```ts
import { TARGET } from "../../load";   // "exercise", or "solution" when SOLUTION=1
const m: typeof import("./solution/TodoApp") = await import(`./${TARGET}/TodoApp.tsx`);
```

```bash
npx vitest run 1-beginner/001-html-css-and-the-dom                # your exercise (fails until you finish it)
SOLUTION=1 npx vitest run 1-beginner/001-html-css-and-the-dom     # the reference solution
npx vitest 1-beginner/001-html-css-and-the-dom                    # watch mode while you work
npx tsc --noEmit -p .                                             # type-check everything
```

`npm test` and `npm run test:solution` run the whole track.

## Lessons

**Beginner**

- [001 · HTML, CSS and the DOM](1-beginner/001-html-css-and-the-dom/): semantic HTML, DOM APIs, events and delegation
- [002 · TypeScript basics](1-beginner/002-typescript-basics/): unions, narrowing, discriminated unions, generics, type guards
- [003 · Fetch and async](1-beginner/003-fetch-and-async/): promises, `fetch` gotchas, timeouts, `AbortController`, retries
- [004 · Forms and validation](1-beginner/004-forms-and-validation/): client vs server validation, accessible errors

**Intermediate**

- [005 · React components and state](2-intermediate/005-react-components-and-state/): props, state, reducers, derived values
- [006 · React effects and data fetching](2-intermediate/006-react-effects-and-data-fetching/): cleanup, race conditions, loading/error states
- [007 · Calling your own backend](2-intermediate/007-calling-your-own-backend/): typed API client, error mapping, CORS, where tokens live
- [008 · Routing](2-intermediate/008-routing/): History API, a tiny router, `useSyncExternalStore`

**Advanced**

- [009 · Web performance](3-advanced/009-web-performance/): Core Web Vitals, debounce/throttle, memoization, virtualization
- [010 · Accessibility](3-advanced/010-accessibility/): roles and names, keyboard support, focus management
- [011 · Frontend testing](3-advanced/011-frontend-testing/): what to test, querying by role, mocking the network
- [012 · Streaming AI responses in a UI](3-advanced/012-streaming-ai-responses-in-a-ui/): `ReadableStream`, SSE parsing, a Stop button
