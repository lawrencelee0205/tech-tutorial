# 002 · TypeScript basics

> Track: `frontend` · Level: beginner · Time: ~25 min

## Why it matters (2 min)
TypeScript is how you get backend-style safety in the browser: renames that don't break silently, API responses with known shapes, and "you forgot a case" errors at compile time. But its types vanish at runtime, so data from the network is still `unknown` until you check it. Knowing where the compiler protects you and where it can't is the judgment call.

## Core concepts (8–10 min)

**Structural, not nominal.** If it has the right shape, it fits. There are no classes needed for data:

```ts
type Todo = { id: number; title: string; done: boolean; tags?: string[] }; // ? = optional
const t: Todo = { id: 1, title: "x", done: false };                         // no `new`
```

**Unions and narrowing.** A value can be one of several types; checks *narrow* it:

```ts
function len(x: string | string[]) {
  if (typeof x === "string") return x.length; // x: string here
  return x.length;                           // x: string[] here
}
```

Narrowing works with `typeof`, `instanceof`, `in`, `=== null`, and your own **type guards** (`function isTodo(x: unknown): x is Todo`).

**Discriminated unions** are TypeScript's sum types (like Rust enums or sealed classes). A shared literal field (`kind`, `type`, `status`) tells the compiler which variant you have:

```ts
type Shape = { kind: "circle"; radius: number } | { kind: "rect"; width: number; height: number };

switch (shape.kind) {
  case "circle": return Math.PI * shape.radius ** 2;
  case "rect":   return shape.width * shape.height;
  default:       return assertNever(shape); // compile error if a case is missing
}
```

You'll see this pattern everywhere in frontends: `{ status: "loading" } | { status: "error"; error } | { status: "success"; data }`.

**`unknown` vs `any`.** `any` turns the checker off. `unknown` means "could be anything; prove it before use". `JSON.parse` and `res.json()` return `any`, so treat their output as `unknown` and validate it at the boundary (by hand, or with a library like Zod).

**Generics** work like in Go, Java or C#, with constraints via `extends`:

```ts
function first<T>(xs: readonly T[]): T | undefined { return xs[0]; }
function pick<T extends object, K extends keyof T>(obj: T, keys: K[]): Pick<T, K> { ... }
```

`keyof T` is the union of T's keys; `Pick`, `Partial`, `Record`, `Omit` are built-in type transformers.

**Gotchas for backend folks:** `number` is a float64 (no int); `null` and `undefined` both exist (`??` handles both); type assertions `x as Todo` *don't check anything* at runtime.

## Hands-on (10–15 min)
Implement the TODOs in `exercise/basics.ts`: `area`, `parsePort`, `isTodo`, `groupBy`, `pick`.

```bash
cd tracks/frontend
npx vitest run 1-beginner/002-typescript-basics
npx tsc --noEmit -p .          # the compiler is half the test in this lesson
```

Done = tests pass and `tsc` is clean. Try adding `{ kind: "square"; side: number }` to `Shape` and watch `tsc` point at the `assertNever` line, then remove it.

## Check yourself
1. Your API client does `const todo = (await res.json()) as Todo`. What does that guarantee at runtime?
2. What does the `default: assertNever(shape)` branch buy you?
3. When would you return `Result<T>` instead of throwing?

<details>
<summary>Answers</summary>

1. Nothing. `as` only silences the compiler. If the server sends `{ "id": "1" }`, your code crashes later, somewhere far from the cause. Validate with a type guard or schema at the boundary.
2. Exhaustiveness checking: when someone adds a new variant, every switch that doesn't handle it fails to compile, instead of silently returning `undefined`.
3. When failure is an expected outcome the caller must handle (user input, validation), not an exceptional one. The return type forces the caller to check `ok`.

</details>

## Go deeper (optional)
- [TypeScript handbook: Narrowing](https://www.typescriptlang.org/docs/handbook/2/narrowing.html)
- [TypeScript handbook: Generics](https://www.typescriptlang.org/docs/handbook/2/generics.html)
- [TypeScript handbook: Utility types](https://www.typescriptlang.org/docs/handbook/utility-types.html)

## Next
→ [003 · Fetch and async](../003-fetch-and-async/)
