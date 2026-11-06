// Lesson 001: render a list into the DOM and handle its events with delegation.

export type Todo = { id: number; title: string; done: boolean };

export type TodoHandlers = {
  onToggle: (id: number) => void;
  onDelete: (id: number) => void;
};

/**
 * Replace the contents of `container` with:
 *
 *   <ul class="todo-list" aria-label="Todos">
 *     <li data-id="1" class="done">
 *       <label><input type="checkbox" checked> <span>Buy milk</span></label>
 *       <button type="button" data-action="delete" aria-label="Delete Buy milk">×</button>
 *     </li>
 *   </ul>
 *
 * or, when there are no todos, `<p class="empty">No todos yet</p>`.
 */
export function renderTodoList(container: HTMLElement, todos: Todo[]): void {
  if (todos.length === 0) {
    const p = document.createElement("p");
    p.className = "empty";
    p.textContent = "No todos yet";
    container.replaceChildren(p);
    return;
  }

  const ul = document.createElement("ul");
  ul.className = "todo-list";
  ul.setAttribute("aria-label", "Todos");

  for (const todo of todos) {
    const li = document.createElement("li");
    li.dataset.id = String(todo.id);
    li.classList.toggle("done", todo.done);

    const label = document.createElement("label");
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = todo.done;
    const title = document.createElement("span");
    title.textContent = todo.title; // textContent, never innerHTML, for user data
    label.append(checkbox, " ", title);

    const del = document.createElement("button");
    del.type = "button";
    del.dataset.action = "delete";
    del.setAttribute("aria-label", `Delete ${todo.title}`);
    del.textContent = "×";

    li.append(label, del);
    ul.append(li);
  }

  container.replaceChildren(ul);
}

/**
 * Attach ONE click listener and ONE change listener to `container` (event delegation)
 * and route events from any todo inside it to the right handler.
 * Works for todos rendered after this call. Returns a function that removes the listeners.
 */
export function attachTodoHandlers(container: HTMLElement, handlers: TodoHandlers): () => void {
  const idOf = (target: EventTarget | null): number | null => {
    if (!(target instanceof Element)) return null;
    const li = target.closest<HTMLElement>("li[data-id]");
    if (!li || !container.contains(li)) return null;
    return Number(li.dataset.id);
  };

  const onClick = (event: MouseEvent) => {
    const target = event.target;
    if (!(target instanceof Element) || !target.closest('[data-action="delete"]')) return;
    const id = idOf(target);
    if (id !== null) handlers.onDelete(id);
  };

  const onChange = (event: Event) => {
    const target = event.target;
    if (!(target instanceof HTMLInputElement) || target.type !== "checkbox") return;
    const id = idOf(target);
    if (id !== null) handlers.onToggle(id);
  };

  container.addEventListener("click", onClick);
  container.addEventListener("change", onChange);
  return () => {
    container.removeEventListener("click", onClick);
    container.removeEventListener("change", onChange);
  };
}

/** Small app: keeps state in memory and re-renders after every change. */
export function mountTodoApp(container: HTMLElement, initial: Todo[]): () => Todo[] {
  let todos = [...initial];
  const rerender = () => renderTodoList(container, todos);

  attachTodoHandlers(container, {
    onToggle: (id) => {
      todos = todos.map((t) => (t.id === id ? { ...t, done: !t.done } : t));
      rerender();
    },
    onDelete: (id) => {
      todos = todos.filter((t) => t.id !== id);
      rerender();
    },
  });

  rerender();
  return () => todos;
}
