import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { TARGET } from "../../load";
import type { FetchMock } from "./solution/fetchMock";
import { UserSearch, type User } from "./UserSearch";

const m: typeof import("./solution/fetchMock") = await import(`./${TARGET}/fetchMock.ts`);

// ---------------------------------------------------------------------------------
// Part 1: unit tests for the mock itself.
// ---------------------------------------------------------------------------------

describe("createFetchMock", () => {
  test("routes by method and path, with params and query", async () => {
    const mock = m.createFetchMock();
    mock.on("GET", "/api/users/:id", (req) => m.json({ id: Number(req.params.id), q: req.url.searchParams.get("q") }));
    const res = await mock.fetch("/api/users/7?q=x");
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ id: 7, q: "x" });
  });

  test("records calls with parsed JSON bodies and headers", async () => {
    const mock = m.createFetchMock();
    mock.on("post", "/api/users", (req) => m.json(req.body, 201));
    const res = await mock.fetch("/api/users", {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: "Bearer t" },
      body: JSON.stringify({ name: "Ada" }),
    });
    expect(res.status).toBe(201);
    expect(mock.calls).toHaveLength(1);
    expect(mock.calls[0]).toMatchObject({ method: "POST", body: { name: "Ada" } });
    expect(mock.calls[0].headers.get("Authorization")).toBe("Bearer t");
    expect(mock.calls[0].url.pathname).toBe("/api/users");
  });

  test("the most recent handler wins (per-test overrides)", async () => {
    const mock = m.createFetchMock();
    mock.on("GET", "/api/health", () => m.json({ ok: true }));
    mock.on("GET", "/api/health", () => m.json({ ok: false }, 503));
    expect((await mock.fetch("/api/health")).status).toBe(503);
  });

  test("method must match too", async () => {
    const mock = m.createFetchMock();
    mock.on("GET", "/api/users", () => m.json([]));
    await expect(mock.fetch("/api/users", { method: "DELETE" })).rejects.toThrow("Unhandled request: DELETE /api/users");
  });

  test("unhandled requests fail loudly", async () => {
    const mock = m.createFetchMock();
    await expect(mock.fetch("/api/nope?x=1")).rejects.toThrow("Unhandled request: GET /api/nope?x=1");
    expect(mock.calls).toHaveLength(0);
  });

  test("an aborted signal rejects with AbortError", async () => {
    const mock = m.createFetchMock();
    mock.on("GET", "/api/users", () => m.json([]));
    const controller = new AbortController();
    controller.abort();
    await expect(mock.fetch("/api/users", { signal: controller.signal })).rejects.toMatchObject({ name: "AbortError" });
  });
});

// ---------------------------------------------------------------------------------
// Part 2: integration tests for <UserSearch>, written the Testing Library way:
// interact like a user, assert on what a user sees, mock only the network.
// ---------------------------------------------------------------------------------

const ada: User = { id: 1, name: "Ada Lovelace", email: "ada@example.com" };
const alan: User = { id: 2, name: "Alan Turing", email: "alan@example.com" };

describe("<UserSearch>", () => {
  let mock: FetchMock;

  beforeEach(() => {
    mock = m.createFetchMock();
    // Default "happy" handler: a tiny fake backend that filters by name.
    mock.on("GET", "/api/users", (req) => {
      const q = (req.url.searchParams.get("q") ?? "").toLowerCase();
      return m.json([ada, alan].filter((u) => u.name.toLowerCase().includes(q)));
    });
    vi.stubGlobal("fetch", mock.fetch); // the component calls the global fetch
  });
  afterEach(() => vi.unstubAllGlobals());

  async function search(text: string) {
    const user = userEvent.setup();
    render(<UserSearch />);
    await user.type(screen.getByRole("searchbox", { name: "Search users" }), text);
    await user.click(screen.getByRole("button", { name: "Search" }));
    return user;
  }

  test("shows matching users", async () => {
    await search("ada");
    const results = await screen.findByRole("list", { name: "Results" });
    expect(results).toHaveTextContent("Ada Lovelace");
    expect(results).not.toHaveTextContent("Alan Turing");
    expect(mock.calls[0].url.searchParams.get("q")).toBe("ada");
  });

  test("encodes the query safely", async () => {
    await search("a&b=c");
    await screen.findByText("No users found");
    expect(mock.calls[0].url.searchParams.get("q")).toBe("a&b=c");
  });

  test("shows an error message when the server fails", async () => {
    mock.on("GET", "/api/users", () => m.json({ error: "db down" }, 500)); // override for this test
    await search("ada");
    expect(await screen.findByRole("alert")).toHaveTextContent("Search failed. Try again.");
    expect(screen.queryByText(/db down/)).not.toBeInTheDocument(); // internals not leaked
  });

  test("shows a loading state while waiting", async () => {
    let release!: () => void;
    mock.on("GET", "/api/users", () => new Promise((r) => (release = () => r(m.json([ada])))));
    await search("ada");
    expect(screen.getByRole("status")).toHaveTextContent("Searching");
    release();
    expect(await screen.findByRole("list", { name: "Results" })).toBeInTheDocument();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  test("does not search for blank input", async () => {
    await search("   ");
    expect(mock.calls).toHaveLength(0);
  });

  // BONUS (see README): add a test that a second search cancels the first, so a slow
  // first response never replaces the second one's results.
});
