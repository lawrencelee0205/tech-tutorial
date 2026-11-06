// Lesson 011: the component under test (given; you don't change it).
// It calls the GLOBAL fetch, like most real code, so tests stub the global.
import { useRef, useState, type FormEvent } from "react";

export type User = { id: number; name: string; email: string };

type State =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "done"; users: User[] }
  | { status: "error" };

export function UserSearch() {
  const [query, setQuery] = useState("");
  const [state, setState] = useState<State>({ status: "idle" });
  const inFlight = useRef<AbortController | null>(null);

  async function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const q = query.trim();
    if (!q) return;

    inFlight.current?.abort(); // a new search cancels the previous one
    const controller = new AbortController();
    inFlight.current = controller;
    setState({ status: "loading" });

    try {
      const res = await fetch(`/api/users?q=${encodeURIComponent(q)}`, { signal: controller.signal });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const users = (await res.json()) as User[];
      if (!controller.signal.aborted) setState({ status: "done", users });
    } catch {
      if (!controller.signal.aborted) setState({ status: "error" });
    }
  }

  return (
    <section>
      <form role="search" onSubmit={onSubmit}>
        <label htmlFor="user-q">Search users</label>
        <input id="user-q" type="search" value={query} onChange={(e) => setQuery(e.target.value)} />
        <button type="submit">Search</button>
      </form>

      {state.status === "loading" && <p role="status">Searching…</p>}
      {state.status === "error" && <p role="alert">Search failed. Try again.</p>}
      {state.status === "done" && state.users.length === 0 && <p>No users found</p>}
      {state.status === "done" && state.users.length > 0 && (
        <ul aria-label="Results">
          {state.users.map((u) => (
            <li key={u.id}>
              {u.name} <small>{u.email}</small>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
