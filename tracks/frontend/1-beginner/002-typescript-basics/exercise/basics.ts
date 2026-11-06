// Lesson 002: TypeScript's type system for someone who already knows a typed language.

// --- Discriminated unions + exhaustive switch ------------------------------------

export type Shape =
  | { kind: "circle"; radius: number }
  | { kind: "rect"; width: number; height: number }
  | { kind: "triangle"; base: number; height: number };

/** Call this in the `default` of a switch: it only compiles if every case is handled. */
export function assertNever(x: never): never {
  throw new Error(`Unexpected value: ${JSON.stringify(x)}`);
}

export function area(shape: Shape): number {
  // TODO: switch (shape.kind) { case "circle": ... } for all three shapes,
  // and `default: return assertNever(shape);` so adding a 4th shape is a compile error.
  // circle: Math.PI * r^2, rect: w * h, triangle: base * height / 2
  void shape;
  throw new Error("TODO: area");
}

// --- Result type instead of exceptions -------------------------------------------

export type Result<T, E = string> = { ok: true; value: T } | { ok: false; error: E };

/** Parse a TCP port from user input. Valid: integer 1..65535, no extra characters. */
export function parsePort(input: string): Result<number> {
  // TODO: trim; reject anything that isn't all digits (Number("8080abc") is NaN but
  // Number("") is 0 and Number("1e3") is 1000, so use a regex like /^\d+$/);
  // reject out-of-range; return { ok: true, value } or { ok: false, error: "..." }.
  void input;
  throw new Error("TODO: parsePort");
}

// --- Validating unknown data (e.g. JSON from an API) ----------------------------

export type Todo = { id: number; title: string; done: boolean; tags?: string[] };

/** Type guard: after `if (isTodo(x))`, TypeScript treats x as Todo. */
export function isTodo(x: unknown): x is Todo {
  // TODO: check typeof x === "object" && x !== null, then each field's typeof.
  // tags is optional, but if present it must be an array of strings.
  // Hint: `const o = x as Record<string, unknown>;` lets you read fields safely.
  void x;
  throw new Error("TODO: isTodo");
}

// --- Generics --------------------------------------------------------------------

/** groupBy([{t:"a"},{t:"b"},{t:"a"}], x => x.t) -> { a: [..2], b: [..1] } */
export function groupBy<T, K extends PropertyKey>(items: readonly T[], keyOf: (item: T) => K): Partial<Record<K, T[]>> {
  // TODO: loop, compute the key, push into out[key] (create the array if missing: `??=`).
  void items;
  void keyOf;
  throw new Error("TODO: groupBy");
}

/** Return a copy of `obj` with only the listed keys. The return type knows which keys remain. */
export function pick<T extends object, K extends keyof T>(obj: T, keys: readonly K[]): Pick<T, K> {
  // TODO: const out = {} as Pick<T, K>; copy each key that exists (`key in obj`).
  void obj;
  void keys;
  throw new Error("TODO: pick");
}
