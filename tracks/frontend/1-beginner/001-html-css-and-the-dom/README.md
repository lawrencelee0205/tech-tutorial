# 001 · HTML, CSS and the DOM

> Track: `frontend` · Level: beginner · Time: ~25 min

## Why it matters (2 min)
Every framework (React, Vue, Svelte) ends up calling the same DOM APIs you'll use here. When a React app misbehaves (a click handler fires twice, a list re-renders slowly, a screen reader can't find a button), the answer is in how the browser's DOM and event model work. Choosing the right element (`<button>` vs a clickable `<div>`) is a judgment call that AI tools still get wrong all the time, and it decides whether your UI works with a keyboard.

## Core concepts (8–10 min)

**HTML is a tree; the DOM is that tree as live objects.** The browser parses HTML into nodes you can read and change from JavaScript:

```ts
const li = document.createElement("li");
li.dataset.id = "7";              // <li data-id="7">
li.textContent = userInput;       // safe: always treated as text
// li.innerHTML = userInput;      // XSS hole: "<img onerror=...>" becomes a real element
list.append(li);
container.replaceChildren(list);  // swap all children in one go
```

**Semantic HTML is free functionality.** Pick elements for what they *are*:

| Use | Instead of | You get for free |
|---|---|---|
| `<button type="button">` | `<div onclick>` | focusable, Enter/Space activate it, announced as "button" |
| `<a href>` | `<span onclick>` for navigation | middle-click, open in new tab, history |
| `<label>` wrapping an `<input>` | text next to an input | clicking the text focuses the input; screen readers read it |
| `<ul>/<li>`, `<nav>`, `<main>` | nested `<div>`s | structure that assistive tech can navigate |

A button that only shows an icon (like `×`) needs an `aria-label` so it has a name.

**Events bubble.** A click on a `<span>` inside a `<li>` inside a `<ul>` fires on the span, then the li, then the ul, up to `document`. So instead of one listener per row, you attach **one listener to the container** and work out which row was hit. This is called **event delegation**:

```ts
container.addEventListener("click", (e) => {
  if (!(e.target instanceof Element)) return;
  const row = e.target.closest<HTMLElement>("li[data-id]"); // nearest ancestor (or self) that matches
  if (row) handle(Number(row.dataset.id));
});
```

Delegation also works for rows added *later*, and there's nothing to clean up when rows are removed. Always keep a way to remove a listener (`removeEventListener` with the same function); leaking listeners is the DOM version of leaking goroutines.

**CSS in one paragraph.** Selectors pick elements (`.done`, `li[data-id]`, `ul > li`); when two rules conflict, the more specific one wins, then the later one. Lay out with **flexbox** (one direction: `display:flex; gap:8px; align-items:center`) or **grid** (two dimensions). Style state with classes (`li.classList.toggle("done", todo.done)`) rather than inline styles, so CSS stays in one place. That's enough CSS to build internal tools.

**Testing without a browser.** The tests run in [jsdom](https://github.com/jsdom/jsdom), a DOM implementation in Node. `element.click()` dispatches a real bubbling click event, and clicking a checkbox also fires `change`.

## Hands-on (10–15 min)
Open `exercise/todoList.ts` and implement:

1. `renderTodoList(container, todos)`: builds the markup described in the doc comment (or an empty state).
2. `attachTodoHandlers(container, { onToggle, onDelete })`: one `click` and one `change` listener on the container, routing to the right todo id; returns a cleanup function.

`mountTodoApp` is given and wires the two together.

```bash
cd tracks/frontend
npx vitest run 1-beginner/001-html-css-and-the-dom
```

Done = all tests pass. Stuck for 10+ minutes? Look at `solution/`.

Bonus: create an `index.html` that imports the module with `<script type="module">`, run `npx vite`, and add a few lines of CSS (strike through `li.done span`).

## Check yourself
1. Why is `div.innerHTML = todo.title` dangerous, and what do you use instead?
2. A list has 5,000 rows, each with its own click listener. What's the alternative, and what else does it fix?
3. Why is `<button>` better than `<div class="btn" onclick=...>`?

<details>
<summary>Answers</summary>

1. The title is parsed as HTML, so a title like `<img src=x onerror=...>` runs script (XSS). Use `textContent` (or a framework that escapes by default).
2. Event delegation: one listener on the list, using `event.target.closest(...)` to find the row. It also handles rows added later and needs no per-row cleanup.
3. A button is focusable, activates on Enter and Space, and is announced as a button by screen readers. A div gives you none of that unless you add `tabindex`, `role` and key handlers yourself.

</details>

## Go deeper (optional)
- [MDN: Introduction to the DOM](https://developer.mozilla.org/en-US/docs/Web/API/Document_Object_Model/Introduction)
- [MDN: Event bubbling](https://developer.mozilla.org/en-US/docs/Learn_web_development/Core/Scripting/Event_bubbling)
- [MDN: HTML elements reference](https://developer.mozilla.org/en-US/docs/Web/HTML/Element)
- [MDN: CSS flexbox](https://developer.mozilla.org/en-US/docs/Learn_web_development/Core/CSS_layout/Flexbox)

## Next
→ [002 · TypeScript basics](../002-typescript-basics/)
