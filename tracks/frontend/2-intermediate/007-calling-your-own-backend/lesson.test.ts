import { TARGET } from "../../load";
import type { FetchFn, Todo } from "./solution/todoClient";

const m: typeof import("./solution/todoClient") = await import(`./${TARGET}/todoClient.ts`);

const BASE = "http://localhost:8080";

/**
 * An in-memory fake of the Go server from tracks/backend lesson 002, behind a fetch function.
 * It also records every request so tests can inspect headers.
 */
function fakeBackend() {
  let nextId = 1;
  const todos = new Map<number, Todo>();
  const requests: { method: string; url: string; headers: Headers; body?: string }[] = [];

  const json = (status: number, body: unknown) =>
    new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

  const fetch: FetchFn = async (url, init = {}) => {
    const method = init.method ?? "GET";
    const headers = new Headers(init.headers);
    const body = typeof init.body === "string" ? init.body : undefined;
    requests.push({ method, url, headers, body });

    const path = url.replace(BASE, "");
    if (path === "/todos" && method === "GET") return json(200, [...todos.values()]);
    if (path === "/todos" && method === "POST") {
      let title = "";
      try {
        title = String(JSON.parse(body ?? "").title ?? "").trim();
      } catch {
        return json(400, { error: "invalid JSON body" });
      }
      if (!title) return json(400, { error: "title is required" });
      const todo = { id: nextId++, title, done: false };
      todos.set(todo.id, todo);
      return json(201, todo);
    }
    const match = path.match(/^\/todos\/([^/]+)$/);
    if (match) {
      const id = Number(match[1]);
      if (!Number.isInteger(id)) return json(400, { error: "invalid id" });
      const todo = todos.get(id);
      if (!todo) return json(404, { error: "todo not found" });
      if (method === "GET") return json(200, todo);
      if (method === "DELETE") {
        todos.delete(id);
        return new Response(null, { status: 204 });
      }
    }
    return json(405, { error: "method not allowed" });
  };
  return { fetch, requests };
}

const respondWith = (res: Response): FetchFn => async () => res;

async function caught(p: Promise<unknown>) {
  try {
    await p;
  } catch (err) {
    return err;
  }
  throw new Error("expected the promise to reject");
}

describe("kindForStatus", () => {
  test.each([
    [400, "validation"],
    [422, "validation"],
    [401, "unauthorized"],
    [403, "unauthorized"],
    [404, "not_found"],
    [500, "server"],
    [503, "server"],
  ])("%i -> %s", (status, kind) => {
    expect(m.kindForStatus(status)).toBe(kind);
  });
});

describe("happy path against the fake backend", () => {
  test("create, list, get, remove", async () => {
    const backend = fakeBackend();
    const client = m.createTodoClient({ baseUrl: BASE + "/", fetch: backend.fetch }); // trailing slash is fine

    const created = await client.create("Write the client");
    expect(created).toEqual({ id: 1, title: "Write the client", done: false });
    expect(await client.list()).toEqual([created]);
    expect(await client.get(1)).toEqual(created);
    await expect(client.remove(1)).resolves.toBeUndefined();
    expect(await client.list()).toEqual([]);

    expect(backend.requests.map((r) => `${r.method} ${r.url}`)).toEqual([
      `POST ${BASE}/todos`,
      `GET ${BASE}/todos`,
      `GET ${BASE}/todos/1`,
      `DELETE ${BASE}/todos/1`,
      `GET ${BASE}/todos`,
    ]);
  });

  test("POST sends a JSON body with Content-Type; GET does not", async () => {
    const backend = fakeBackend();
    const client = m.createTodoClient({ baseUrl: BASE, fetch: backend.fetch });
    await client.create("x");
    await client.list();
    const [post, get] = backend.requests;
    expect(post.headers.get("Content-Type")).toBe("application/json");
    expect(JSON.parse(post.body!)).toEqual({ title: "x" });
    expect(get.headers.get("Content-Type")).toBeNull();
    expect(get.headers.get("Accept")).toBe("application/json");
  });

  test("sends the bearer token when there is one, and reads it on every request", async () => {
    const backend = fakeBackend();
    let token: string | null = null;
    const client = m.createTodoClient({ baseUrl: BASE, fetch: backend.fetch, getToken: () => token });
    await client.list();
    token = "abc123";
    await client.list();
    expect(backend.requests[0].headers.get("Authorization")).toBeNull();
    expect(backend.requests[1].headers.get("Authorization")).toBe("Bearer abc123");
  });
});

describe("error mapping", () => {
  test("400 -> validation with the server's message", async () => {
    const client = m.createTodoClient({ baseUrl: BASE, fetch: fakeBackend().fetch });
    const err = await caught(client.create("   "));
    expect(err).toBeInstanceOf(m.ApiError);
    expect(err).toMatchObject({ kind: "validation", status: 400, message: "title is required" });
  });

  test("404 -> not_found", async () => {
    const client = m.createTodoClient({ baseUrl: BASE, fetch: fakeBackend().fetch });
    expect(await caught(client.get(99))).toMatchObject({ kind: "not_found", status: 404 });
    expect(await caught(client.remove(99))).toMatchObject({ kind: "not_found", status: 404 });
  });

  test("401 -> unauthorized and calls onUnauthorized", async () => {
    const onUnauthorized = vi.fn();
    const client = m.createTodoClient({
      baseUrl: BASE,
      fetch: respondWith(new Response(JSON.stringify({ error: "token expired" }), { status: 401 })),
      onUnauthorized,
    });
    expect(await caught(client.list())).toMatchObject({ kind: "unauthorized", message: "token expired" });
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });

  test("5xx -> server, without leaking the body", async () => {
    const client = m.createTodoClient({
      baseUrl: BASE,
      fetch: respondWith(new Response(JSON.stringify({ error: "pq: connection refused" }), { status: 502 })),
    });
    const err = (await caught(client.list())) as Error;
    expect(err).toMatchObject({ kind: "server", status: 502 });
    expect(err.message).not.toContain("pq:");
  });

  test("non-JSON error body still maps cleanly", async () => {
    const client = m.createTodoClient({
      baseUrl: BASE,
      fetch: respondWith(new Response("<html>Bad Request</html>", { status: 400 })),
    });
    expect(await caught(client.list())).toMatchObject({ kind: "validation", status: 400 });
  });

  test("fetch rejecting (offline, CORS) -> network", async () => {
    const client = m.createTodoClient({
      baseUrl: BASE,
      fetch: async () => {
        throw new TypeError("Failed to fetch");
      },
    });
    expect(await caught(client.list())).toMatchObject({ kind: "network" });
  });

  test("AbortError is rethrown as is, not turned into a network error", async () => {
    const client = m.createTodoClient({
      baseUrl: BASE,
      fetch: async () => {
        throw new DOMException("The operation was aborted", "AbortError");
      },
    });
    const err = await caught(client.list(new AbortController().signal));
    expect(err).not.toBeInstanceOf(m.ApiError);
    expect((err as Error).name).toBe("AbortError");
  });

  test("2xx with the wrong shape -> bad_response", async () => {
    const client = m.createTodoClient({
      baseUrl: BASE,
      fetch: respondWith(new Response(JSON.stringify({ id: "1", title: "x" }), { status: 200 })),
    });
    expect(await caught(client.get(1))).toMatchObject({ kind: "bad_response" });
  });

  test("2xx with invalid JSON -> bad_response", async () => {
    const client = m.createTodoClient({ baseUrl: BASE, fetch: respondWith(new Response("not json", { status: 200 })) });
    expect(await caught(client.list())).toMatchObject({ kind: "bad_response" });
  });
});
