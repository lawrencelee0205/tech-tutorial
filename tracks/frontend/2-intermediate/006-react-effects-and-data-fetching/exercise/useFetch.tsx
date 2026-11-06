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

  // Always calls the latest `fetcher`, but is not a dependency of the effect. (Given.)
  const load = useEffectEvent((k: string, signal: AbortSignal) => fetcher(k, signal));

  useEffect(() => {
    // TODO:
    // 1. key === null -> setState({ status: "idle" }) and return.
    // 2. const controller = new AbortController(); let ignore = false;
    // 3. setState({ status: "loading" });
    //    load(key, controller.signal).then(data => ..., err => ...)
    //    and only call setState if !ignore.
    //    Errors may not be Error instances: wrap with new Error(String(err)).
    // 4. return a cleanup function: ignore = true; controller.abort();
    void key;
    void load;
    void setState;
  }, [key, attempt]);

  // TODO: reload should bump `attempt` (it's in the effect's dependency list).
  const reload = useCallback(() => void setAttempt, []);

  throw new Error("TODO: useFetch (remove this line when the effect is done)");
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

  // TODO: switch (result.status) and render each case as described above.
  // Narrowing on `status` gives you result.data / result.error with the right types.
  void result;
  return null;
}
