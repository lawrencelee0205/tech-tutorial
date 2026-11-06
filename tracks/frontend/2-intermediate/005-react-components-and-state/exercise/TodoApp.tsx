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
  // TODO: switch (action.type) with one case per action.
  //   added:       [...todos, { id, title: action.title, done: false }]
  //   toggled:     todos.map(t => t.id === action.id ? { ...t, done: !t.done } : t)
  //   deleted:     todos.filter(...)
  //   clearedDone: todos.filter(...)
  // NOT allowed: todos.push(...), t.done = !t.done (mutation -> React won't re-render).
  void todos;
  void action;
  throw new Error("TODO: todosReducer");
}

export function visibleTodos(todos: Todo[], filter: Filter): Todo[] {
  // TODO: "all" -> everything, "active" -> not done, "done" -> done.
  void todos;
  void filter;
  throw new Error("TODO: visibleTodos");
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
  const left = 0; // TODO: number of todos that are not done

  function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    // TODO: trim the draft; ignore empty input; dispatch an "added" action; clear the draft.
    void dispatch;
  }

  return (
    <section>
      <form onSubmit={handleSubmit}>
        <label htmlFor="new-todo">New todo</label>
        {/* TODO: make this a controlled input: onChange should call setDraft(e.target.value) */}
        <input id="new-todo" value={draft} onChange={() => void setDraft} />
        <button type="submit">Add</button>
      </form>

      <div role="group" aria-label="Filter">
        {FILTERS.map((f) => (
          // TODO: aria-pressed should be true for the active filter; clicking sets the filter.
          <button key={f} type="button" aria-pressed={false} onClick={() => void setFilter}>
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
            onToggle={() => {
              /* TODO: dispatch a "toggled" action */
            }}
            onDelete={() => {
              /* TODO: dispatch a "deleted" action */
            }}
          />
        ))}
      </ul>

      {/* TODO: "1 item left" (singular) vs "N items left" */}
      <p>{`${left} items left`}</p>
      <button type="button" onClick={() => {/* TODO: dispatch "clearedDone" */}}>
        Clear completed
      </button>
    </section>
  );
}
