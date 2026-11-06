// Lesson 007: a typed client for the todo API from tracks/backend lesson 002.
//
//   GET    /todos       -> 200, Todo[]
//   POST   /todos       -> 201, Todo        400 {"error": "title is required"}
//   GET    /todos/{id}  -> 200, Todo        400 bad id, 404 missing
//   DELETE /todos/{id}  -> 204, no body     404 missing

export type Todo = { id: number; title: string; done: boolean };

export type FetchFn = (input: string, init?: RequestInit) => Promise<Response>;

/** Every failure the UI might need to treat differently. */
export type ApiErrorKind =
  | "validation" // 400 / 422: show the message next to the form
  | "unauthorized" // 401 / 403: send the user to log in
  | "not_found" // 404: show "not found", maybe navigate away
  | "server" // 5xx or anything unexpected from the server: "try again later"
  | "network" // fetch rejected: offline, DNS, CORS
  | "bad_response"; // 2xx but the body isn't what we expected

export class ApiError extends Error {
  constructor(
    public readonly kind: ApiErrorKind,
    message: string,
    public readonly status?: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export type ClientOptions = {
  /** e.g. "http://localhost:8080" or "/api" (with a dev proxy). No trailing slash needed. */
  baseUrl: string;
  fetch?: FetchFn;
  /** Returns the current access token, if any. Called on every request. */
  getToken?: () => string | null | undefined;
  /** Called on 401 so the app can clear its session and redirect to login. */
  onUnauthorized?: () => void;
};

export type TodoClient = {
  list(signal?: AbortSignal): Promise<Todo[]>;
  get(id: number, signal?: AbortSignal): Promise<Todo>;
  create(title: string): Promise<Todo>;
  remove(id: number): Promise<void>;
};

export function isTodo(x: unknown): x is Todo {
  if (typeof x !== "object" || x === null) return false;
  const o = x as Record<string, unknown>;
  return typeof o.id === "number" && typeof o.title === "string" && typeof o.done === "boolean";
}

/** Map an HTTP status to an error kind. */
export function kindForStatus(status: number): ApiErrorKind {
  if (status === 400 || status === 422) return "validation";
  if (status === 401 || status === 403) return "unauthorized";
  if (status === 404) return "not_found";
  return "server";
}

export function createTodoClient(opts: ClientOptions): TodoClient {
  const doFetch = opts.fetch ?? ((input, init) => fetch(input, init));
  const base = opts.baseUrl.replace(/\/+$/, "");

  /**
   * Send a request and return the parsed JSON body (or undefined for 204).
   * Throws ApiError for every failure; rethrows AbortError untouched.
   */
  async function request(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<unknown> {
    const headers = new Headers({ Accept: "application/json" });
    if (body !== undefined) headers.set("Content-Type", "application/json");
    const token = opts.getToken?.();
    if (token) headers.set("Authorization", `Bearer ${token}`);

    let res: Response;
    try {
      res = await doFetch(base + path, {
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
        signal,
      });
    } catch (err) {
      // Cancellation is not a failure. (Check .name: DOMException isn't an Error subclass everywhere.)
      if ((err as { name?: unknown } | null)?.name === "AbortError") throw err;
      throw new ApiError("network", "Could not reach the server");
    }

    if (!res.ok) {
      const kind = kindForStatus(res.status);
      if (res.status === 401) opts.onUnauthorized?.();
      // The backend sends {"error": "..."}; use it for 4xx, never show 5xx details.
      let message = `Request failed (${res.status})`;
      if (kind !== "server") {
        try {
          const data: unknown = await res.json();
          if (typeof data === "object" && data !== null && typeof (data as { error?: unknown }).error === "string") {
            message = (data as { error: string }).error;
          }
        } catch {
          /* non-JSON error body: keep the default message */
        }
      }
      throw new ApiError(kind, message, res.status);
    }

    if (res.status === 204) return undefined;
    try {
      return await res.json();
    } catch {
      throw new ApiError("bad_response", "Response was not valid JSON", res.status);
    }
  }

  const todoPath = (id: number) => {
    if (!Number.isInteger(id)) throw new ApiError("validation", "id must be an integer");
    return `/todos/${encodeURIComponent(String(id))}`;
  };

  return {
    async list(signal) {
      const data = await request("GET", "/todos", undefined, signal);
      if (!Array.isArray(data) || !data.every(isTodo)) throw new ApiError("bad_response", "Expected a list of todos");
      return data;
    },
    async get(id, signal) {
      const data = await request("GET", todoPath(id), undefined, signal);
      if (!isTodo(data)) throw new ApiError("bad_response", "Expected a todo");
      return data;
    },
    async create(title) {
      const data = await request("POST", "/todos", { title });
      if (!isTodo(data)) throw new ApiError("bad_response", "Expected a todo");
      return data;
    },
    async remove(id) {
      await request("DELETE", todoPath(id));
    },
  };
}
