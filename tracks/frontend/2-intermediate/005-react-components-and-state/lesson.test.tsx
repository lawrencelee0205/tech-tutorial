import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { TARGET } from "../../load";
import type { Todo } from "./solution/TodoApp";

const m: typeof import("./solution/TodoApp") = await import(`./${TARGET}/TodoApp.tsx`);

const initial: Todo[] = [
  { id: 1, title: "Write tests", done: false },
  { id: 2, title: "Ship it", done: true },
];

describe("todosReducer (pure, immutable)", () => {
  test("added: appends with the next id", () => {
    const next = m.todosReducer(initial, { type: "added", title: "New" });
    expect(next).toEqual([...initial, { id: 3, title: "New", done: false }]);
    expect(m.todosReducer([], { type: "added", title: "First" })[0].id).toBe(1);
  });

  test("toggled: flips one todo without mutating the old state", () => {
    const before = structuredClone(initial);
    const next = m.todosReducer(initial, { type: "toggled", id: 1 });
    expect(next[0].done).toBe(true);
    expect(initial).toEqual(before); // old state untouched
    expect(next).not.toBe(initial);
    expect(next[1]).toBe(initial[1]); // unchanged todos keep their identity
  });

  test("deleted and clearedDone", () => {
    expect(m.todosReducer(initial, { type: "deleted", id: 1 }).map((t) => t.id)).toEqual([2]);
    expect(m.todosReducer(initial, { type: "clearedDone" }).map((t) => t.id)).toEqual([1]);
  });

  test("visibleTodos filters", () => {
    expect(m.visibleTodos(initial, "all")).toHaveLength(2);
    expect(m.visibleTodos(initial, "active").map((t) => t.id)).toEqual([1]);
    expect(m.visibleTodos(initial, "done").map((t) => t.id)).toEqual([2]);
  });
});

describe("<TodoApp>", () => {
  const items = () => within(screen.getByRole("list", { name: "Todos" })).queryAllByRole("listitem");

  test("adds a todo from the form and clears the input", async () => {
    const user = userEvent.setup();
    render(<m.TodoApp />);
    const input = screen.getByLabelText("New todo");
    await user.type(input, "  Learn React  ");
    await user.click(screen.getByRole("button", { name: "Add" }));
    expect(items()).toHaveLength(1);
    expect(items()[0]).toHaveTextContent("Learn React");
    expect(input).toHaveValue("");
  });

  test("Enter submits; empty input is ignored", async () => {
    const user = userEvent.setup();
    render(<m.TodoApp />);
    await user.type(screen.getByLabelText("New todo"), "   {Enter}");
    expect(items()).toHaveLength(0);
    await user.type(screen.getByLabelText("New todo"), "Via enter{Enter}");
    expect(items()).toHaveLength(1);
  });

  test("toggling updates the remaining count", async () => {
    const user = userEvent.setup();
    render(<m.TodoApp initialTodos={initial} />);
    expect(screen.getByText("1 item left")).toBeInTheDocument();
    await user.click(screen.getByRole("checkbox", { name: "Write tests" }));
    expect(screen.getByText("0 items left")).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "Write tests" })).toBeChecked();
  });

  test("deletes a todo", async () => {
    const user = userEvent.setup();
    render(<m.TodoApp initialTodos={initial} />);
    await user.click(screen.getByRole("button", { name: "Delete Ship it" }));
    expect(items()).toHaveLength(1);
    expect(screen.queryByText("Ship it")).not.toBeInTheDocument();
  });

  test("filters, with the active filter marked as pressed", async () => {
    const user = userEvent.setup();
    render(<m.TodoApp initialTodos={initial} />);
    expect(screen.getByRole("button", { name: "all" })).toHaveAttribute("aria-pressed", "true");

    await user.click(screen.getByRole("button", { name: "active" }));
    expect(screen.getByRole("button", { name: "active" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "all" })).toHaveAttribute("aria-pressed", "false");
    expect(items().map((li) => li.textContent)).toEqual([expect.stringContaining("Write tests")]);

    await user.click(screen.getByRole("button", { name: "done" }));
    expect(items().map((li) => li.textContent)).toEqual([expect.stringContaining("Ship it")]);
  });

  test("clear completed", async () => {
    const user = userEvent.setup();
    render(<m.TodoApp initialTodos={initial} />);
    await user.click(screen.getByRole("button", { name: "Clear completed" }));
    expect(items()).toHaveLength(1);
    expect(screen.getByText("1 item left")).toBeInTheDocument();
  });
});
