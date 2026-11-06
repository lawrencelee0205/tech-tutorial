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
  const doFetch = opts.fetch ?? fetch;
  const controller = new AbortController();
  let timedOut = false;

  // Forward the caller's cancellation into our controller.
  const onAbort = () => controller.abort(opts.signal?.reason);
  if (opts.signal?.aborted) onAbort();
  opts.signal?.addEventListener("abort", onAbort);

  const timer =
    opts.timeoutMs === undefined
      ? undefined
      : setTimeout(() => {
          timedOut = true;
          controller.abort();
        }, opts.timeoutMs);

  try {
    const res = await doFetch(url, { headers: { Accept: "application/json" }, signal: controller.signal });
    if (!res.ok) throw new HttpError(res.status, await res.text());
    return (await res.json()) as T;
  } catch (err) {
    if (timedOut) throw new TimeoutError(opts.timeoutMs!);
    throw err;
  } finally {
    clearTimeout(timer); // always clean up, success or failure
    opts.signal?.removeEventListener("abort", onAbort);
  }
}

/**
 * Fetch several URLs in parallel and return results in the same order.
 * Fails fast if any request fails.
 */
export function getAll<T>(urls: string[], opts: GetJSONOptions = {}): Promise<T[]> {
  return Promise.all(urls.map((url) => getJSON<T>(url, opts)));
}

export type RetryOptions = {
  retries: number;
  delayMs: number;
  /** Which errors are worth retrying. */
  shouldRetry?: (err: unknown) => boolean;
};

/** Retry 5xx and network errors (TypeError from fetch); never retry 4xx or aborts. */
export function isRetryable(err: unknown): boolean {
  if (err instanceof HttpError) return err.status >= 500;
  return err instanceof TypeError; // fetch rejects with TypeError on network failure
}

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/**
 * Call `fn`; on a retryable error wait and try again, up to `retries` extra times.
 * The delay doubles each attempt (exponential backoff): delayMs, 2*delayMs, 4*delayMs...
 */
export async function withRetry<T>(fn: () => Promise<T>, opts: RetryOptions): Promise<T> {
  const shouldRetry = opts.shouldRetry ?? isRetryable;
  for (let attempt = 0; ; attempt++) {
    try {
      return await fn(); // `return await` so the catch below sees the rejection
    } catch (err) {
      if (attempt >= opts.retries || !shouldRetry(err)) throw err;
      await sleep(opts.delayMs * 2 ** attempt);
    }
  }
}
