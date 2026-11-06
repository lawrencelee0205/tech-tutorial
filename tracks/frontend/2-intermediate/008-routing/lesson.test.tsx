import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { act } from "react";
import { TARGET } from "../../load";
import type { Route, Router } from "./solution/router";

const m: typeof import("./solution/router") = await import(`./${TARGET}/router.ts`);

const routes: Route[] = [
  { name: "home", path: "/" },
  { name: "todos", path: "/todos" },
  { name: "todo", path: "/todos/:id" },
  { name: "docs", path: "/docs/*" },
];

beforeEach(() => {
  window.history.replaceState(null, "", "/");
});

describe("matchPath", () => {
  test.each([
    ["/", "/", {}],
    ["/todos", "/todos", {}],
    ["/todos", "/todos/", {}],
    ["/todos/:id", "/todos/42", { id: "42" }],
    ["/users/:uid/todos/:id", "/users/7/todos/9", { uid: "7", id: "9" }],
    ["/todos/:id", "/todos/a%20b", { id: "a b" }],
    ["/docs/*", "/docs/guide/intro", { "*": "guide/intro" }],
  ])("%s matches %s", (pattern, path, params) => {
    expect(m.matchPath(pattern, path)).toEqual(params);
  });

  test.each([
    ["/todos", "/"],
    ["/todos/:id", "/todos"],
    ["/todos/:id", "/todos/1/edit"],
    ["/todos", "/users"],
  ])("%s does not match %s", (pattern, path) => {
    expect(m.matchPath(pattern, path)).toBeNull();
  });
});

describe("resolve", () => {
  test("first match wins and query is parsed", () => {
    expect(m.resolve(routes, "/todos/3?tab=notes#top")).toEqual({
      name: "todo",
      params: { id: "3" },
      query: { tab: "notes" },
      pathname: "/todos/3",
    });
  });

  test("no match -> name null (your 404 page)", () => {
    expect(m.resolve(routes, "/nope").name).toBeNull();
  });
});

describe("createRouter", () => {
  let router: Router;
  let stop: (() => void) | undefined;
  beforeEach(() => {
    router = m.createRouter(routes);
    stop = router.start();
  });
  afterEach(() => stop?.());

  test("navigate pushes history, updates current, notifies subscribers", () => {
    const listener = vi.fn();
    router.subscribe(listener);
    const lengthBefore = window.history.length;

    router.navigate("/todos/5");
    expect(window.location.pathname).toBe("/todos/5");
    expect(window.history.length).toBe(lengthBefore + 1);
    expect(router.current()).toMatchObject({ name: "todo", params: { id: "5" } });
    expect(listener).toHaveBeenCalledTimes(1);
  });

  test("navigate with replace does not add a history entry", () => {
    const lengthBefore = window.history.length;
    router.navigate("/todos", { replace: true });
    expect(window.history.length).toBe(lengthBefore);
    expect(router.current().name).toBe("todos");
  });

  test("current() returns the same object until the URL changes", () => {
    const a = router.current();
    expect(router.current()).toBe(a);
    router.navigate("/todos");
    expect(router.current()).not.toBe(a);
  });

  test("back/forward (popstate) updates the route", () => {
    router.navigate("/todos/1");
    window.history.replaceState(null, "", "/todos"); // simulate the browser restoring a URL
    window.dispatchEvent(new PopStateEvent("popstate"));
    expect(router.current().name).toBe("todos");
  });

  test("intercepts plain clicks on same-origin links", () => {
    document.body.innerHTML = `<a href="/todos/7?x=1"><span>Open todo</span></a>`;
    const event = new MouseEvent("click", { bubbles: true, cancelable: true, button: 0 });
    document.querySelector("span")!.dispatchEvent(event);
    expect(event.defaultPrevented).toBe(true);
    expect(router.current()).toMatchObject({ name: "todo", params: { id: "7" }, query: { x: "1" } });
  });

  test.each([
    ["ctrl-click (new tab)", `<a href="/todos">x</a>`, { ctrlKey: true }],
    ["target=_blank", `<a href="/todos" target="_blank">x</a>`, {}],
    ["download link", `<a href="/todos" download>x</a>`, {}],
    ["other origin", `<a href="https://example.com/todos">x</a>`, {}],
  ])("leaves %s to the browser", (_label, html, init) => {
    document.body.innerHTML = html;
    const event = new MouseEvent("click", { bubbles: true, cancelable: true, button: 0, ...init });
    // Stop jsdom from trying to follow the link. window listeners run after document ones.
    const block = (e: Event) => e.preventDefault();
    window.addEventListener("click", block);
    document.querySelector("a")!.dispatchEvent(event);
    window.removeEventListener("click", block);
    expect(router.current().name).toBe("home");
  });

  test("stop() removes the listeners", () => {
    stop?.();
    document.body.innerHTML = `<a href="/todos">x</a>`;
    const event = new MouseEvent("click", { bubbles: true, cancelable: true, button: 0 });
    const block = (e: Event) => e.preventDefault(); // keep jsdom from navigating
    window.addEventListener("click", block);
    document.querySelector("a")!.dispatchEvent(event);
    window.removeEventListener("click", block);
    expect(router.current().name).toBe("home");
    stop = () => {};
  });
});

describe("useRoute in a React app", () => {
  function App({ router }: { router: Router }) {
    const route = m.useRoute(router);
    return (
      <>
        <nav>
          <a href="/">Home</a> <a href="/todos">Todos</a> <a href="/todos/2">Todo 2</a>
        </nav>
        <main>
          {route.name === "home" && <h1>Home</h1>}
          {route.name === "todos" && <h1>All todos</h1>}
          {route.name === "todo" && <h1>Todo #{route.params.id}</h1>}
          {route.name === null && <h1>Not found</h1>}
        </main>
      </>
    );
  }

  test("clicking links renders the matching page; back works", async () => {
    const user = userEvent.setup();
    const router = m.createRouter(routes);
    const stop = router.start();
    render(<App router={router} />);
    expect(screen.getByRole("heading")).toHaveTextContent("Home");

    await user.click(screen.getByRole("link", { name: "Todo 2" }));
    expect(screen.getByRole("heading")).toHaveTextContent("Todo #2");

    await user.click(screen.getByRole("link", { name: "Todos" }));
    expect(screen.getByRole("heading")).toHaveTextContent("All todos");

    act(() => router.navigate("/missing"));
    expect(screen.getByRole("heading")).toHaveTextContent("Not found");
    stop();
  });
});
