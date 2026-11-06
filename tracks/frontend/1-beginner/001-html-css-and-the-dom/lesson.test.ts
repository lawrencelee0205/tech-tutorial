import { TARGET } from "../../load";

const m: typeof import("./solution/todoList") = await import(`./${TARGET}/todoList.ts`);

const todos = [
  { id: 1, title: "Buy milk", done: false },
  { id: 2, title: "Ship feature", done: true },
];

let container: HTMLElement;
beforeEach(() => {
  container = document.createElement("div");
  document.body.replaceChildren(container);
});

describe("renderTodoList", () => {
  test("renders a labelled list with one li per todo", () => {
    m.renderTodoList(container, todos);
    const ul = container.querySelector("ul");
    expect(ul).not.toBeNull();
    expect(ul).toHaveAttribute("aria-label", "Todos");
    const items = container.querySelectorAll("li");
    expect(items).toHaveLength(2);
    expect(items[0].dataset.id).toBe("1");
    expect(items[0]).toHaveTextContent("Buy milk");
  });

  test("reflects done state on the checkbox and the li class", () => {
    m.renderTodoList(container, todos);
    const [first, second] = container.querySelectorAll("li");
    expect(first.querySelector<HTMLInputElement>('input[type="checkbox"]')!.checked).toBe(false);
    expect(second.querySelector<HTMLInputElement>('input[type="checkbox"]')!.checked).toBe(true);
    expect(first).not.toHaveClass("done");
    expect(second).toHaveClass("done");
  });

  test("delete buttons are real buttons with an accessible name", () => {
    m.renderTodoList(container, todos);
    const btn = container.querySelector("li button")!;
    expect(btn.tagName).toBe("BUTTON");
    expect(btn).toHaveAttribute("type", "button");
    expect(btn).toHaveAttribute("aria-label", "Delete Buy milk");
  });

  test("treats titles as text, not HTML", () => {
    m.renderTodoList(container, [{ id: 1, title: '<img src=x onerror="alert(1)">', done: false }]);
    expect(container.querySelector("img")).toBeNull();
    expect(container).toHaveTextContent('<img src=x onerror="alert(1)">');
  });

  test("shows an empty state and replaces previous content", () => {
    m.renderTodoList(container, todos);
    m.renderTodoList(container, []);
    expect(container.querySelector("ul")).toBeNull();
    expect(container.querySelector("p.empty")).toHaveTextContent("No todos yet");
  });
});

describe("attachTodoHandlers", () => {
  test("routes delete clicks and checkbox changes by id", () => {
    const onToggle = vi.fn();
    const onDelete = vi.fn();
    m.renderTodoList(container, todos);
    m.attachTodoHandlers(container, { onToggle, onDelete });

    container.querySelectorAll<HTMLButtonElement>("li button")[1].click();
    expect(onDelete).toHaveBeenCalledWith(2);

    container.querySelector<HTMLInputElement>('li input[type="checkbox"]')!.click();
    expect(onToggle).toHaveBeenCalledWith(1);
  });

  test("ignores clicks that are not on a delete button", () => {
    const onDelete = vi.fn();
    m.renderTodoList(container, todos);
    m.attachTodoHandlers(container, { onToggle: vi.fn(), onDelete });
    container.querySelector<HTMLElement>("li span")!.click();
    container.click();
    expect(onDelete).not.toHaveBeenCalled();
  });

  test("works for items rendered after attaching (delegation)", () => {
    const onDelete = vi.fn();
    m.attachTodoHandlers(container, { onToggle: vi.fn(), onDelete });
    m.renderTodoList(container, [{ id: 42, title: "Later", done: false }]);
    container.querySelector<HTMLButtonElement>("li button")!.click();
    expect(onDelete).toHaveBeenCalledWith(42);
  });

  test("returns a cleanup function that removes the listeners", () => {
    const onDelete = vi.fn();
    m.renderTodoList(container, todos);
    const detach = m.attachTodoHandlers(container, { onToggle: vi.fn(), onDelete });
    detach();
    container.querySelector<HTMLButtonElement>("li button")!.click();
    expect(onDelete).not.toHaveBeenCalled();
  });
});

test("mountTodoApp: toggle and delete update the DOM", () => {
  const getTodos = m.mountTodoApp(container, todos);
  container.querySelector<HTMLInputElement>('li input[type="checkbox"]')!.click();
  expect(container.querySelector("li")).toHaveClass("done");

  container.querySelector<HTMLButtonElement>("li button")!.click();
  expect(container.querySelectorAll("li")).toHaveLength(1);
  expect(getTodos().map((t) => t.id)).toEqual([2]);
});
