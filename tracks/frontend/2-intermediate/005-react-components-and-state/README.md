# 005 · React components and state

> Track: `frontend` · Level: intermediate · Time: ~25 min

## Why it matters (2 min)
In lesson 001 you re-rendered the whole list by hand after every change and kept state in a closure. React makes that the model: **UI = f(state)**. You describe what the screen should look like for a given state, and React updates the DOM. Most React bugs come from fighting that model (mutating state, duplicating it, storing what could be computed), and AI tools generate those bugs readily. Recognising them is the skill.

## Core concepts (8–10 min)

**Components are functions that return JSX.** Props come in, JSX goes out. JSX is just function calls (`<li>` → `jsx("li", ...)`), so you use normal JavaScript for loops (`.map`) and conditions (`&&`, ternaries). Text inside `{}` is escaped automatically, which fixes the `innerHTML` problem from lesson 001.

```tsx
function TodoItem({ todo, onToggle }: { todo: Todo; onToggle: (id: number) => void }) {
  return <li><input type="checkbox" checked={todo.done} onChange={() => onToggle(todo.id)} /> {todo.title}</li>;
}
```

**State.** `useState` gives you a value and a setter. Calling the setter schedules a re-render with the new value. For several related updates, `useReducer` keeps the logic in one pure function you can unit-test without React:

```tsx
const [todos, dispatch] = useReducer(todosReducer, initialTodos);
dispatch({ type: "toggled", id: 3 });   // todosReducer(todos, action) -> new todos
```

**Never mutate state.** React decides whether to re-render by comparing references (`Object.is`). `todos.push(x); setTodos(todos)` passes the *same* array, so nothing happens. Return new arrays and objects: `[...todos, x]`, `todos.map(...)`, `{ ...t, done: !t.done }`.

**Don't store what you can compute.** The filtered list and the "items left" count are *derived* from `todos` + `filter`. Storing them in their own `useState` means keeping three things in sync by hand, and they will drift.

| Keep in state | Derive during render |
|---|---|
| `todos`, `filter`, `draft` input text | visible todos, count left, "is the form valid" |

**Data down, events up.** `TodoItem` doesn't own todos; it gets one via props and calls `onToggle`. The state lives in the nearest common parent that needs it ("lifting state up").

**Controlled inputs.** `<input value={draft} onChange={e => setDraft(e.target.value)} />`: React state is the source of truth for the input.

**Keys.** In lists, `key={todo.id}` tells React which item is which between renders. Using the array index breaks when items are inserted or deleted (state and focus end up on the wrong row).

**Testing.** [Testing Library](https://testing-library.com/docs/react-testing-library/intro/) renders into jsdom and finds elements the way a user would: `getByRole("button", { name: "Add" })`, `getByLabelText("New todo")`. `userEvent` types and clicks like a real user.

## Hands-on (10–15 min)
In `exercise/TodoApp.tsx`:

1. Implement `todosReducer` and `visibleTodos` (pure functions; the first tests cover them alone).
2. Fill in the TODOs in `TodoApp`: the controlled input, submit handler, filter buttons, toggle/delete/clear dispatches and the "items left" text.

```bash
cd tracks/frontend
npx vitest run 2-intermediate/005-react-components-and-state
```

Done = all tests pass. Stuck for 10+ minutes? Look at `solution/`.

## Check yourself
1. `const next = todos; next[0].done = true; setTodos(next);` What happens and why?
2. Someone adds `const [count, setCount] = useState(0)` and updates it in every handler. What would you suggest?
3. Why is `key={index}` a problem for a list where items can be deleted?

<details>
<summary>Answers</summary>

1. Probably nothing re-renders: `next` is the same array reference, so React thinks state didn't change. It also mutates the old state, which breaks anything that compares previous and current values.
2. Derive it during render: `todos.filter(t => !t.done).length`. One source of truth can't get out of sync.
3. After deleting item 0, every other item's index changes, so React reuses the wrong component instances: local state, focus and uncontrolled input values move to the wrong rows.

</details>

## Go deeper (optional)
- [react.dev: Thinking in React](https://react.dev/learn/thinking-in-react)
- [react.dev: Updating arrays in state](https://react.dev/learn/updating-arrays-in-state)
- [react.dev: Choosing the state structure](https://react.dev/learn/choosing-the-state-structure)
- [react.dev: Extracting state logic into a reducer](https://react.dev/learn/extracting-state-logic-into-a-reducer)

## Next
→ [006 · React effects and data fetching](../006-react-effects-and-data-fetching/)
