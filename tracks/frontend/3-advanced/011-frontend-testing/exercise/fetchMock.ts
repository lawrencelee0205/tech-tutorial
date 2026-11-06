// Lesson 011: a tiny network mock for tests (the idea behind MSW, in ~60 lines).

export type MockRequest = {
  method: string;
  url: URL;
  /** Values captured from ":name" segments in the handler's path. */
  params: Record<string, string>;
  headers: Headers;
  /** Parsed JSON body if it was JSON, the raw string otherwise, undefined if none. */
  body: unknown;
};

export type Handler = (req: MockRequest) => Response | Promise<Response>;

/** Build a JSON response. (Given.) */
export function json(body: unknown, init: number | ResponseInit = 200): Response {
  const opts = typeof init === "number" ? { status: init } : init;
  return new Response(JSON.stringify(body), {
    ...opts,
    headers: { "Content-Type": "application/json", ...(opts.headers as Record<string, string> | undefined) },
  });
}

/** Match "/api/users/:id" against "/api/users/7" -> { id: "7" }, or null. (Given.) */
export function matchPath(pattern: string, pathname: string): Record<string, string> | null {
  const pat = pattern.split("/").filter(Boolean);
  const segs = pathname.split("/").filter(Boolean);
  if (pat.length !== segs.length) return null;
  const params: Record<string, string> = {};
  for (let i = 0; i < pat.length; i++) {
    if (pat[i].startsWith(":")) params[pat[i].slice(1)] = decodeURIComponent(segs[i]);
    else if (pat[i] !== segs[i]) return null;
  }
  return params;
}

export type FetchMock = {
  /** A drop-in replacement for window.fetch. */
  fetch: (input: string | URL, init?: RequestInit) => Promise<Response>;
  /** Register a handler. Later registrations win, so a test can override a default. */
  on(method: string, path: string, handler: Handler): void;
  /** Every request the code under test made, in order. */
  calls: MockRequest[];
};

/**
 * Create a mock. Relative URLs like "/api/users?q=a" are resolved against `origin`.
 * - The handler for the matching method + path answers (path matching ignores the query string).
 * - If several match, the most recently registered one wins.
 * - An unmatched request REJECTS with Error("Unhandled request: GET /api/x"), so tests
 *   fail loudly instead of hanging or silently returning undefined.
 * - If init.signal is already aborted, reject with a DOMException named "AbortError".
 */
export function createFetchMock(origin = "http://localhost"): FetchMock {
  const handlers: { method: string; path: string; handler: Handler }[] = [];
  const calls: MockRequest[] = [];

  async function fetch(input: string | URL, init: RequestInit = {}): Promise<Response> {
    // TODO:
    // 1. Already-aborted signal -> throw new DOMException("...", "AbortError").
    // 2. const url = new URL(input, origin); method = (init.method ?? "GET").toUpperCase()
    // 3. body: if init.body is a string, JSON.parse it (fall back to the raw string).
    // 4. Walk `handlers` from the LAST to the first; the first with the same method and a
    //    non-null matchPath(h.path, url.pathname) wins: build the MockRequest
    //    (headers: new Headers(init.headers)), push it to `calls`, return h.handler(req).
    // 5. Nothing matched -> throw new Error(`Unhandled request: ${method} ${url.pathname}${url.search}`)
    void input;
    void init;
    void origin;
    throw new Error("TODO: fetch mock");
  }

  return {
    fetch,
    calls,
    on(method, path, handler) {
      // TODO: store it (uppercase the method).
      void method;
      void path;
      void handler;
      void handlers;
      throw new Error("TODO: on");
    },
  };
}
