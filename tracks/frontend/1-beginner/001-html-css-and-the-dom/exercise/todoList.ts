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
  // TODO:
  // - Build elements with document.createElement, set text with .textContent
  //   (never innerHTML with user data: a title like "<img onerror=...>" must stay text).
  // - li.dataset.id = String(todo.id); li.classList.toggle("done", todo.done)
  // - checkbox.type = "checkbox"; checkbox.checked = todo.done
  // - Finish with container.replaceChildren(ul) (or the empty-state <p>).
  void container;
  void todos;
  throw new Error("TODO: renderTodoList");
}

/**
 * Attach ONE click listener and ONE change listener to `container` (event delegation)
 * and route events from any todo inside it to the right handler.
 * Works for todos rendered after this call. Returns a function that removes the listeners.
 */
export function attachTodoHandlers(container: HTMLElement, handlers: TodoHandlers): () => void {
  // TODO:
  // - click: if event.target is inside [data-action="delete"], find the
  //   enclosing li with target.closest("li[data-id]") and call handlers.onDelete(id).
  // - change: if event.target is a checkbox, call handlers.onToggle(id) the same way.
  // - Remember event.target may not be an Element: check `instanceof Element`.
  // - Return () => { container.removeEventListener(...) x2 }.
  void container;
  void handlers;
  throw new Error("TODO: attachTodoHandlers");
}

/** Small app: keeps state in memory and re-renders after every change. (Given.) */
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
