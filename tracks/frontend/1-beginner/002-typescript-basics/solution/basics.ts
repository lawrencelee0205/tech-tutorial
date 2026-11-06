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
  switch (shape.kind) {
    case "circle":
      return Math.PI * shape.radius ** 2; // narrowed: shape.radius exists here
    case "rect":
      return shape.width * shape.height;
    case "triangle":
      return (shape.base * shape.height) / 2;
    default:
      return assertNever(shape);
  }
}

// --- Result type instead of exceptions -------------------------------------------

export type Result<T, E = string> = { ok: true; value: T } | { ok: false; error: E };

/** Parse a TCP port from user input. Valid: integer 1..65535, no extra characters. */
export function parsePort(input: string): Result<number> {
  const trimmed = input.trim();
  if (!/^\d+$/.test(trimmed)) return { ok: false, error: "port must be a whole number" };
  const port = Number(trimmed);
  if (port < 1 || port > 65535) return { ok: false, error: "port must be between 1 and 65535" };
  return { ok: true, value: port };
}

// --- Validating unknown data (e.g. JSON from an API) ----------------------------

export type Todo = { id: number; title: string; done: boolean; tags?: string[] };

/** Type guard: after `if (isTodo(x))`, TypeScript treats x as Todo. */
export function isTodo(x: unknown): x is Todo {
  if (typeof x !== "object" || x === null) return false;
  const o = x as Record<string, unknown>;
  return (
    typeof o.id === "number" &&
    typeof o.title === "string" &&
    typeof o.done === "boolean" &&
    (o.tags === undefined || (Array.isArray(o.tags) && o.tags.every((t) => typeof t === "string")))
  );
}

// --- Generics --------------------------------------------------------------------

/** groupBy([{t:"a"},{t:"b"},{t:"a"}], x => x.t) -> { a: [..2], b: [..1] } */
export function groupBy<T, K extends PropertyKey>(items: readonly T[], keyOf: (item: T) => K): Partial<Record<K, T[]>> {
  const out: Partial<Record<K, T[]>> = {};
  for (const item of items) {
    const key = keyOf(item);
    (out[key] ??= []).push(item);
  }
  return out;
}

/** Return a copy of `obj` with only the listed keys. The return type knows which keys remain. */
export function pick<T extends object, K extends keyof T>(obj: T, keys: readonly K[]): Pick<T, K> {
  const out = {} as Pick<T, K>;
  for (const key of keys) {
    if (key in obj) out[key] = obj[key];
  }
  return out;
}
