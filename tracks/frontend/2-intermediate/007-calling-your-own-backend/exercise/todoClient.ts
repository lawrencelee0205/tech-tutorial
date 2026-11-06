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
  // TODO: 400/422 -> "validation", 401/403 -> "unauthorized", 404 -> "not_found", else "server"
  void status;
  throw new Error("TODO: kindForStatus");
}

export function createTodoClient(opts: ClientOptions): TodoClient {
  const doFetch = opts.fetch ?? ((input, init) => fetch(input, init));
  const base = opts.baseUrl.replace(/\/+$/, "");

  /**
   * Send a request and return the parsed JSON body (or undefined for 204).
   * Throws ApiError for every failure; rethrows AbortError untouched.
   */
  async function request(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<unknown> {
    // TODO:
    // 1. Headers: Accept: application/json; Content-Type: application/json only when there
    //    is a body; Authorization: `Bearer ${token}` when opts.getToken?.() returns one.
    // 2. await doFetch(base + path, { method, headers, body: JSON.stringify(body), signal })
    //    in a try/catch: err.name === "AbortError" -> rethrow as is; anything else ->
    //    new ApiError("network", "Could not reach the server").
    // 3. !res.ok -> kind = kindForStatus(status); on 401 call opts.onUnauthorized?.();
    //    for non-"server" kinds use the backend's {"error": "..."} as the message if present
    //    (the body may not be JSON!); for 5xx use a generic `Request failed (${status})`.
    //    throw new ApiError(kind, message, res.status)
    // 4. 204 -> return undefined; otherwise return await res.json()
    //    (invalid JSON -> ApiError "bad_response").
    void doFetch;
    void base;
    void method;
    void path;
    void body;
    void signal;
    throw new Error("TODO: request");
  }

  const todoPath = (id: number) => {
    if (!Number.isInteger(id)) throw new ApiError("validation", "id must be an integer");
    return `/todos/${encodeURIComponent(String(id))}`;
  };

  return {
    // Given as an example: validate the shape, because `res.json()` is just `any`.
    async list(signal) {
      const data = await request("GET", "/todos", undefined, signal);
      if (!Array.isArray(data) || !data.every(isTodo)) throw new ApiError("bad_response", "Expected a list of todos");
      return data;
    },
    async get(id, signal) {
      // TODO: GET todoPath(id); check isTodo, else ApiError("bad_response", ...)
      void id;
      void signal;
      void todoPath;
      throw new Error("TODO: get");
    },
    async create(title) {
      // TODO: POST /todos with body { title }; check isTodo
      void title;
      throw new Error("TODO: create");
    },
    async remove(id) {
      // TODO: DELETE todoPath(id); returns nothing
      void id;
      throw new Error("TODO: remove");
    },
  };
}
