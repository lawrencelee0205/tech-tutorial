// Lesson 005: React components, props, state and derived values.
import { useReducer, useState, type FormEvent } from "react";

export type Todo = { id: number; title: string; done: boolean };
export type Filter = "all" | "active" | "done";

export type Action =
  | { type: "added"; title: string }
  | { type: "toggled"; id: number }
  | { type: "deleted"; id: number }
  | { type: "clearedDone" };

/**
 * Pure function: (old state, action) -> new state. Never mutate `todos`;
 * return a new array (and new objects for changed todos) so React sees the change.
 * New ids are max(existing id) + 1, or 1 for an empty list.
 */
export function todosReducer(todos: Todo[], action: Action): Todo[] {
  switch (action.type) {
    case "added": {
      const id = todos.reduce((max, t) => Math.max(max, t.id), 0) + 1;
      return [...todos, { id, title: action.title, done: false }];
    }
    case "toggled":
      return todos.map((t) => (t.id === action.id ? { ...t, done: !t.done } : t));
    case "deleted":
      return todos.filter((t) => t.id !== action.id);
    case "clearedDone":
      return todos.filter((t) => !t.done);
  }
}

export function visibleTodos(todos: Todo[], filter: Filter): Todo[] {
  if (filter === "active") return todos.filter((t) => !t.done);
  if (filter === "done") return todos.filter((t) => t.done);
  return todos;
}

type TodoItemProps = {
  todo: Todo;
  onToggle: (id: number) => void;
  onDelete: (id: number) => void;
};

/** A presentational component: data in via props, events out via callbacks. (Given.) */
export function TodoItem({ todo, onToggle, onDelete }: TodoItemProps) {
  return (
    <li className={todo.done ? "done" : undefined}>
      <label>
        <input type="checkbox" checked={todo.done} onChange={() => onToggle(todo.id)} /> {todo.title}
      </label>
      <button type="button" aria-label={`Delete ${todo.title}`} onClick={() => onDelete(todo.id)}>
        ×
      </button>
    </li>
  );
}

const FILTERS: Filter[] = ["all", "active", "done"];

export function TodoApp({ initialTodos = [] }: { initialTodos?: Todo[] }) {
  const [todos, dispatch] = useReducer(todosReducer, initialTodos);
  const [draft, setDraft] = useState("");
  const [filter, setFilter] = useState<Filter>("all");

  // Derived values: computed during render, NOT stored in state.
  const shown = visibleTodos(todos, filter);
  const left = todos.filter((t) => !t.done).length;

  function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const title = draft.trim();
    if (!title) return;
    dispatch({ type: "added", title });
    setDraft("");
  }

  return (
    <section>
      <form onSubmit={handleSubmit}>
        <label htmlFor="new-todo">New todo</label>
        <input id="new-todo" value={draft} onChange={(e) => setDraft(e.target.value)} />
        <button type="submit">Add</button>
      </form>

      <div role="group" aria-label="Filter">
        {FILTERS.map((f) => (
          <button key={f} type="button" aria-pressed={filter === f} onClick={() => setFilter(f)}>
            {f}
          </button>
        ))}
      </div>

      <ul aria-label="Todos">
        {shown.map((todo) => (
          // key: a stable id, never the array index
          <TodoItem
            key={todo.id}
            todo={todo}
            onToggle={(id) => dispatch({ type: "toggled", id })}
            onDelete={(id) => dispatch({ type: "deleted", id })}
          />
        ))}
      </ul>

      <p>{left === 1 ? "1 item left" : `${left} items left`}</p>
      <button type="button" onClick={() => dispatch({ type: "clearedDone" })}>
        Clear completed
      </button>
    </section>
  );
}
