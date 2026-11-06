import { TARGET } from "../../load";

const m: typeof import("./solution/basics") = await import(`./${TARGET}/basics.ts`);

describe("area (discriminated union)", () => {
  test.each([
    [{ kind: "circle", radius: 2 } as const, Math.PI * 4],
    [{ kind: "rect", width: 3, height: 4 } as const, 12],
    [{ kind: "triangle", base: 6, height: 2 } as const, 6],
  ])("%o", (shape, expected) => {
    expect(m.area(shape)).toBeCloseTo(expected);
  });

  test("throws on an unknown kind that sneaked in at runtime (e.g. from JSON)", () => {
    expect(() => m.area({ kind: "hexagon" } as unknown as import("./solution/basics").Shape)).toThrow(/Unexpected/);
  });
});

describe("parsePort (Result type)", () => {
  test.each([
    ["8080", 8080],
    [" 443 ", 443],
    ["65535", 65535],
  ])("accepts %j", (input, port) => {
    expect(m.parsePort(input)).toEqual({ ok: true, value: port });
  });

  test.each(["", "0", "65536", "80abc", "1e3", "-1", "3.5"])("rejects %j with a message", (input) => {
    const r = m.parsePort(input);
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.error).toMatch(/port/);
  });
});

describe("isTodo (type guard)", () => {
  test("accepts valid todos", () => {
    expect(m.isTodo({ id: 1, title: "a", done: false })).toBe(true);
    expect(m.isTodo({ id: 1, title: "a", done: true, tags: ["x"] })).toBe(true);
  });

  test.each([
    null,
    undefined,
    "todo",
    [],
    { id: "1", title: "a", done: false },
    { id: 1, title: "a" },
    { id: 1, title: "a", done: "no" },
    { id: 1, title: "a", done: false, tags: [1] },
    { id: 1, title: "a", done: false, tags: "x" },
  ])("rejects %j", (value) => {
    expect(m.isTodo(value)).toBe(false);
  });
});

describe("generics", () => {
  test("groupBy groups by the computed key, keeping order", () => {
    const people = [
      { name: "Ann", team: "api" },
      { name: "Bo", team: "web" },
      { name: "Cy", team: "api" },
    ];
    const g = m.groupBy(people, (p) => p.team);
    expect(g.api?.map((p) => p.name)).toEqual(["Ann", "Cy"]);
    expect(g.web?.map((p) => p.name)).toEqual(["Bo"]);
    expect(m.groupBy([], (x: number) => x)).toEqual({});
  });

  test("pick copies only the listed keys", () => {
    const user = { id: 1, email: "a@b.c", passwordHash: "secret" };
    const safe = m.pick(user, ["id", "email"]);
    expect(safe).toEqual({ id: 1, email: "a@b.c" });
    expect("passwordHash" in safe).toBe(false);
  });
});
