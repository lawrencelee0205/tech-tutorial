import { TARGET } from "../../load";

const m: typeof import("./solution/http") = await import(`./${TARGET}/http.ts`);

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

/** A fake fetch that never answers, but rejects like the real one when aborted. */
const hangingFetch: import("./solution/http").FetchFn = (_url, init) =>
  new Promise((_resolve, reject) => {
    const signal = init?.signal;
    if (signal?.aborted) return reject(new DOMException("Aborted", "AbortError"));
    signal?.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")));
  });

describe("getJSON", () => {
  test("returns parsed JSON and sends Accept + a signal", async () => {
    const fetch = vi.fn(async () => json({ id: 1 }));
    await expect(m.getJSON("/todos/1", { fetch })).resolves.toEqual({ id: 1 });

    const [url, init] = fetch.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/todos/1");
    expect(new Headers(init.headers).get("Accept")).toBe("application/json");
    expect(init.signal).toBeDefined();
  });

  test("throws HttpError with status and body on non-2xx", async () => {
    const fetch = async () => new Response("not here", { status: 404 });
    const err = await m.getJSON("/x", { fetch }).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(m.HttpError);
    expect(err).toMatchObject({ status: 404, body: "not here" });
  });

  test("lets network errors propagate", async () => {
    const fetch = async (): Promise<Response> => {
      throw new TypeError("Failed to fetch");
    };
    await expect(m.getJSON("/x", { fetch })).rejects.toThrow(TypeError);
  });

  test("aborts and throws TimeoutError when the timeout fires", async () => {
    let seenSignal: AbortSignal | undefined;
    const fetch: import("./solution/http").FetchFn = (url, init) => {
      seenSignal = init?.signal ?? undefined;
      return hangingFetch(url, init);
    };
    await expect(m.getJSON("/slow", { fetch, timeoutMs: 20 })).rejects.toBeInstanceOf(m.TimeoutError);
    expect(seenSignal?.aborted).toBe(true);
  });

  test("aborts when the caller's signal aborts (and that is not a timeout)", async () => {
    const caller = new AbortController();
    const p = m.getJSON("/slow", { fetch: hangingFetch, signal: caller.signal, timeoutMs: 10_000 });
    caller.abort();
    const err = await p.catch((e: unknown) => e);
    expect(err).not.toBeInstanceOf(m.TimeoutError);
    expect((err as Error).name).toBe("AbortError");
  });

  test("an already-aborted signal aborts immediately", async () => {
    const caller = new AbortController();
    caller.abort();
    await expect(m.getJSON("/x", { fetch: hangingFetch, signal: caller.signal })).rejects.toMatchObject({
      name: "AbortError",
    });
  });
});

describe("getAll", () => {
  test("runs requests in parallel and keeps input order", async () => {
    let inFlight = 0;
    let maxInFlight = 0;
    const fetch = async (url: string) => {
      inFlight++;
      maxInFlight = Math.max(maxInFlight, inFlight);
      await new Promise((r) => setTimeout(r, url === "/a" ? 20 : 1)); // /a finishes last
      inFlight--;
      return json({ url });
    };
    const results = await m.getAll<{ url: string }>(["/a", "/b", "/c"], { fetch });
    expect(results.map((r) => r.url)).toEqual(["/a", "/b", "/c"]);
    expect(maxInFlight).toBe(3);
  });

  test("rejects if any request fails", async () => {
    const fetch = async (url: string) => (url === "/b" ? new Response("", { status: 500 }) : json({}));
    await expect(m.getAll(["/a", "/b"], { fetch })).rejects.toBeInstanceOf(m.HttpError);
  });
});

describe("retries", () => {
  test("isRetryable: 5xx and network errors yes, 4xx and others no", () => {
    expect(m.isRetryable(new m.HttpError(503, ""))).toBe(true);
    expect(m.isRetryable(new TypeError("Failed to fetch"))).toBe(true);
    expect(m.isRetryable(new m.HttpError(400, ""))).toBe(false);
    expect(m.isRetryable(new m.HttpError(404, ""))).toBe(false);
    expect(m.isRetryable(new DOMException("Aborted", "AbortError"))).toBe(false);
  });

  test("withRetry retries until success", async () => {
    const fn = vi
      .fn<() => Promise<string>>()
      .mockRejectedValueOnce(new m.HttpError(503, ""))
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValueOnce("ok");
    await expect(m.withRetry(fn, { retries: 3, delayMs: 1 })).resolves.toBe("ok");
    expect(fn).toHaveBeenCalledTimes(3);
  });

  test("withRetry gives up after `retries` extra attempts", async () => {
    const fn = vi.fn(async () => {
      throw new m.HttpError(500, "");
    });
    await expect(m.withRetry(fn, { retries: 2, delayMs: 1 })).rejects.toBeInstanceOf(m.HttpError);
    expect(fn).toHaveBeenCalledTimes(3);
  });

  test("withRetry does not retry a 4xx", async () => {
    const fn = vi.fn(async () => {
      throw new m.HttpError(422, "");
    });
    await expect(m.withRetry(fn, { retries: 5, delayMs: 1 })).rejects.toMatchObject({ status: 422 });
    expect(fn).toHaveBeenCalledTimes(1);
  });

  test("withRetry backs off exponentially", async () => {
    vi.useFakeTimers();
    try {
      const fn = vi
        .fn<() => Promise<string>>()
        .mockRejectedValueOnce(new m.HttpError(503, ""))
        .mockRejectedValueOnce(new m.HttpError(503, ""))
        .mockResolvedValueOnce("ok");
      const p = m.withRetry(fn, { retries: 2, delayMs: 100 });
      await vi.advanceTimersByTimeAsync(99);
      expect(fn).toHaveBeenCalledTimes(1);
      await vi.advanceTimersByTimeAsync(1); // first retry after 100ms
      expect(fn).toHaveBeenCalledTimes(2);
      await vi.advanceTimersByTimeAsync(199);
      expect(fn).toHaveBeenCalledTimes(2);
      await vi.advanceTimersByTimeAsync(1); // second retry 200ms later
      await expect(p).resolves.toBe("ok");
    } finally {
      vi.useRealTimers();
    }
  });
});
