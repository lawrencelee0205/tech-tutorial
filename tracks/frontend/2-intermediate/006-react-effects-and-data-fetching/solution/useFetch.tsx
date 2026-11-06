// Lesson 006: effects, cleanup, loading/error states and race conditions.
import { useCallback, useEffect, useEffectEvent, useState } from "react";

export type FetchState<T> =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "success"; data: T }
  | { status: "error"; error: Error };

/** Loads the resource for `key`. Must stop work when `signal` aborts. */
export type Fetcher<T> = (key: string, signal: AbortSignal) => Promise<T>;

/**
 * Fetch data for `key` whenever it changes.
 * - key === null -> { status: "idle" }, no request
 * - otherwise "loading" -> "success" | "error"
 * - when key changes or the component unmounts, abort the old request and IGNORE its
 *   result, so a slow old response can never overwrite a newer one
 * - reload() fetches the same key again
 * - a new `fetcher` function identity (e.g. an inline arrow) must NOT trigger a refetch
 */
export function useFetch<T>(key: string | null, fetcher: Fetcher<T>): FetchState<T> & { reload: () => void } {
  const [state, setState] = useState<FetchState<T>>(key === null ? { status: "idle" } : { status: "loading" });
  const [attempt, setAttempt] = useState(0);

  // Always calls the latest `fetcher`, but is not a dependency of the effect.
  const load = useEffectEvent((k: string, signal: AbortSignal) => fetcher(k, signal));

  useEffect(() => {
    if (key === null) {
      setState({ status: "idle" });
      return;
    }
    const controller = new AbortController();
    let ignore = false; // guards against fetchers that don't honour the signal

    setState({ status: "loading" });
    load(key, controller.signal).then(
      (data) => {
        if (!ignore) setState({ status: "success", data });
      },
      (err: unknown) => {
        if (!ignore) setState({ status: "error", error: err instanceof Error ? err : new Error(String(err)) });
      },
    );

    return () => {
      ignore = true;
      controller.abort();
    };
  }, [key, attempt]);

  const reload = useCallback(() => setAttempt((a) => a + 1), []);
  return { ...state, reload };
}

export type User = { id: string; name: string; email: string };

/**
 * idle    -> <p>Pick a user</p>
 * loading -> <p role="status">Loading…</p>
 * error   -> <div role="alert">Could not load user: {message} <button>Retry</button></div>
 * success -> <h2>{name}</h2><p>{email}</p>
 */
export function UserCard({ userId, fetchUser }: { userId: string | null; fetchUser: Fetcher<User> }) {
  const result = useFetch(userId, fetchUser);

  switch (result.status) {
    case "idle":
      return <p>Pick a user</p>;
    case "loading":
      return <p role="status">Loading…</p>;
    case "error":
      return (
        <div role="alert">
          Could not load user: {result.error.message}{" "}
          <button type="button" onClick={result.reload}>
            Retry
          </button>
        </div>
      );
    case "success":
      return (
        <article>
          <h2>{result.data.name}</h2>
          <p>{result.data.email}</p>
        </article>
      );
  }
}
