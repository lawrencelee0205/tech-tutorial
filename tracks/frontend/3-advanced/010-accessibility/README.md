# 010 · Accessibility

> Track: `frontend` · Level: advanced · Time: ~30 min

## Why it matters (2 min)
Keyboard users, screen-reader users, people with tremors or low vision, and everyone on a laptop with a broken trackpad all use your UI. In many places accessibility is also a legal requirement (the European Accessibility Act, ADA, Section 508). The good news for an engineer: most of it is structure, not design. Correct elements, names, focus and keyboard handling. Generated UI code very often ships "div soup" that looks fine and is unusable without a mouse; this lesson trains you to catch it.

## Core concepts (8–10 min)

**The accessibility tree.** Browsers expose each element to assistive technology as a **role** (button, link, tab, dialog), a **name** ("Delete account") and **state** (selected, expanded, invalid). Native elements come with all three. That's the whole case for semantic HTML from lesson 001.

**First rule of ARIA: don't use ARIA if a native element does the job.** `<button>` beats `<div role="button" tabindex="0" onKeyDown=...>`. ARIA only *describes*; it adds no behaviour. When there's no native element (tabs, comboboxes, a custom modal), follow the [WAI-ARIA Authoring Practices](https://www.w3.org/WAI/ARIA/apg/patterns/) pattern exactly, because screen-reader users expect it.

**Names and descriptions.**

| Need | Use |
|---|---|
| name a form field | `<label for>` (or wrap the input) |
| name an icon-only button | `aria-label="Close"` |
| name a region by its visible heading | `aria-labelledby="heading-id"` |
| extra help or error text | `aria-describedby="hint-id"` |

**Keyboard.** Everything clickable must be reachable with Tab and work with Enter/Space. Composite widgets use a **roving tabindex**: the whole tab list is *one* Tab stop (the selected tab has `tabIndex=0`, the rest `-1`) and arrow keys move within it. Never remove the focus outline without replacing it (`:focus-visible`).

**Focus management** is the part frameworks can't do for you:
- Opening a modal: move focus into it, **trap** Tab inside, close on Escape.
- Closing it: **return focus** to the element that opened it, or keyboard users are dumped at the top of the page.
- After client-side navigation (lesson 008): move focus to the new page's heading or main region.

The native `<dialog>` element with `showModal()` gives you the trap, Escape and inertness of the background for free in modern browsers. This lesson builds it by hand so you know what to check, and because jsdom doesn't implement `showModal`.

**Testing by role** (`getByRole("tab", { name: "Billing" })`) fails when the role or name is missing, so your tests double as accessibility checks. For broader automated coverage, add [axe-core](https://github.com/dequelabs/axe-core) to tests or CI, and try your UI with a real screen reader (VoiceOver: Cmd+F5; NVDA on Windows) at least once. Automated tools catch perhaps a third of issues.

## Hands-on (10–15 min)
`exercise/widgets.tsx` contains a `Tabs` and a `ConfirmDialog` that work with a mouse only. Fix them following the doc comments: roles, names, `aria-selected`/`aria-controls`, roving tabindex and arrow keys for the tabs; role, labelling, initial focus, focus trap, Escape and focus return for the dialog.

```bash
cd tracks/frontend
npx vitest run 3-advanced/010-accessibility
```

Done = all tests pass. Stuck for 10+ minutes? Look at `solution/`.

Bonus: open a page with the solution's components in a browser, unplug your mouse (figuratively), and use only Tab, Shift+Tab, arrows, Enter and Escape.

## Check yourself
1. A teammate writes `<div className="btn" onClick={save}>Save</div>`. List what's broken for keyboard and screen-reader users.
2. Why does a tab list use one Tab stop plus arrow keys, instead of making every tab a Tab stop?
3. After closing a modal, focus goes to `<body>`. Why is that a problem?

<details>
<summary>Answers</summary>

1. It isn't focusable (no Tab stop), Enter/Space do nothing, and it's announced as plain text, not a button. Use `<button type="button">`.
2. That's the expected pattern for composite widgets: Tab moves *between* widgets, arrows move *within* one. Otherwise keyboard users have to tab through every tab to reach the content.
3. Keyboard and screen-reader users lose their place and have to navigate from the top of the page again. Return focus to the trigger (or the next logical element if the trigger was removed).

</details>

## Go deeper (optional)
- [WAI-ARIA APG: Tabs pattern](https://www.w3.org/WAI/ARIA/apg/patterns/tabs/)
- [WAI-ARIA APG: Dialog (modal) pattern](https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/)
- [MDN: ARIA](https://developer.mozilla.org/en-US/docs/Web/Accessibility/ARIA)
- [MDN: `<dialog>`](https://developer.mozilla.org/en-US/docs/Web/HTML/Reference/Elements/dialog)
- [Testing Library: queries by priority](https://testing-library.com/docs/queries/about#priority)

## Next
→ [011 · Frontend testing](../011-frontend-testing/)
