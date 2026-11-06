// Lesson 003: fetch, promises, async/await, timeouts and cancellation.

/** The fetch function signature. Taking it as a parameter makes code testable. */
export type FetchFn = (input: string, init?: RequestInit) => Promise<Response>;

/** Thrown for any non-2xx response. fetch itself does NOT throw on 404 or 500. */
export class HttpError extends Error {
  constructor(
    public readonly status: number,
    public readonly body: string,
  ) {
    super(`HTTP ${status}`);
    this.name = "HttpError";
  }
}

/** Thrown when our own timeout fires (as opposed to the caller cancelling). */
export class TimeoutError extends Error {
  constructor(ms: number) {
    super(`Request timed out after ${ms}ms`);
    this.name = "TimeoutError";
  }
}

export type GetJSONOptions = {
  fetch?: FetchFn;
  /** Caller-controlled cancellation, e.g. the user navigated away. */
  signal?: AbortSignal;
  /** Abort the request if it takes longer than this. */
  timeoutMs?: number;
};

/**
 * GET `url` and parse the JSON body.
 * - non-2xx  -> throws HttpError(status, body text)
 * - timeout  -> aborts the request and throws TimeoutError
 * - caller's signal aborts -> the request is aborted (fetch rejects with an AbortError)
 */
export async function getJSON<T = unknown>(url: string, opts: GetJSONOptions = {}): Promise<T> {
  // TODO:
  // 1. const doFetch = opts.fetch ?? fetch; const controller = new AbortController();
  // 2. If opts.signal is given: abort your controller when it aborts
  //    (check .aborted first, then addEventListener("abort", ...)).
  // 3. If opts.timeoutMs is given: setTimeout that remembers `timedOut = true` and aborts.
  // 4. try { res = await doFetch(url, { headers: { Accept: "application/json" }, signal: controller.signal });
  //          if (!res.ok) throw new HttpError(res.status, await res.text());
  //          return await res.json(); }
  //    catch: if timedOut, throw new TimeoutError(ms) instead of the AbortError.
  //    finally: clearTimeout and removeEventListener.
  void url;
  void opts;
  throw new Error("TODO: getJSON");
}

/**
 * Fetch several URLs in parallel and return results in the same order.
 * Fails fast if any request fails.
 */
export function getAll<T>(urls: string[], opts: GetJSONOptions = {}): Promise<T[]> {
  // TODO: start ALL requests first, then wait for all of them: Promise.all(urls.map(...)).
  // (A for-loop with `await` inside would run them one after another.)
  void urls;
  void opts;
  throw new Error("TODO: getAll");
}

export type RetryOptions = {
  retries: number;
  delayMs: number;
  /** Which errors are worth retrying. */
  shouldRetry?: (err: unknown) => boolean;
};

/** Retry 5xx and network errors (TypeError from fetch); never retry 4xx or aborts. */
export function isRetryable(err: unknown): boolean {
  // TODO: HttpError -> status >= 500; TypeError -> true; anything else -> false.
  void err;
  throw new Error("TODO: isRetryable");
}

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/**
 * Call `fn`; on a retryable error wait and try again, up to `retries` extra times.
 * The delay doubles each attempt (exponential backoff): delayMs, 2*delayMs, 4*delayMs...
 */
export async function withRetry<T>(fn: () => Promise<T>, opts: RetryOptions): Promise<T> {
  // TODO: loop attempt = 0, 1, 2...; `return await fn()` inside try;
  // in catch: rethrow if attempt >= opts.retries or !(opts.shouldRetry ?? isRetryable)(err),
  // otherwise `await sleep(opts.delayMs * 2 ** attempt)`.
  void fn;
  void opts;
  void sleep;
  throw new Error("TODO: withRetry");
}
