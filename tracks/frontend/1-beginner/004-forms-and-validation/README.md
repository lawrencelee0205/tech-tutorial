# 004 · Forms and validation

> Track: `frontend` · Level: beginner · Time: ~25 min

## Why it matters (2 min)
Forms are where users hand your backend data, and where most frontend frustration happens: errors that appear nowhere near the field, a submit button you can click five times, server errors shown as `[object Object]`. Getting the split right between client checks (fast feedback) and server checks (the real rules) is a design decision that spans both sides of the stack, which is exactly where an end-to-end engineer adds value.

## Core concepts (8–10 min)

**Client vs server validation.**

| | Client-side | Server-side |
|---|---|---|
| Purpose | instant feedback, fewer round trips | the actual rules; security |
| Can be bypassed? | yes (curl, devtools) | no |
| Knows about other data? | no ("is this email taken?" needs the server) | yes |

So: validate on the client for UX, validate *again* on the server, and design an error format the client can map back to fields, for example a `422` with `{"errors":[{"field":"email","message":"Email is taken"}]}`.

**Reading a form.** `new FormData(form)` collects named inputs. Handle `submit` on the `<form>` (not `click` on the button) so that pressing Enter works too, and call `event.preventDefault()` to stop the browser's full-page POST.

**Native validation vs your own.** `<input type="email" required minlength="8">` gives you browser-styled popups for free. Many apps add `novalidate` and render their own messages for consistent wording and server errors. Keep the attributes either way; they also set the mobile keyboard (`type="email"`) and help password managers (`autocomplete="new-password"`).

**Accessible errors.** A red border means nothing to a screen reader. The pattern:

```html
<label for="email">Email</label>
<input id="email" name="email" aria-invalid="true" aria-describedby="email-error">
<p id="email-error">Enter a valid email address</p>   <!-- read out when the input is focused -->
<div id="form-error" role="alert"></div>             <!-- announced as soon as text appears -->
```

Then **move focus to the first invalid field**, so keyboard and screen-reader users land where the problem is.

**Submission state.** Disable the button while the request is in flight (and guard in code, since a disabled button isn't the only way to submit). Always re-enable it in `finally`. Show 5xx errors as a generic message: never echo server internals to users.

## Hands-on (10–15 min)
In `exercise/signupForm.ts` (`readValues` is given), implement `validateSignup`, `mapServerErrors`, `showErrors` and `bindSignupForm`. The test file contains the form markup the code runs against; read it first.

```bash
cd tracks/frontend
npx vitest run 1-beginner/004-forms-and-validation
```

Done = all tests pass. Stuck for 10+ minutes? Look at `solution/`.

## Check yourself
1. Your client already checks that the password is 8+ characters. Can the server skip that check?
2. Why listen for `submit` on the form instead of `click` on the button?
3. What do `aria-describedby` and `role="alert"` each do?

<details>
<summary>Answers</summary>

1. No. Anyone can send the request directly. Client validation is a UX feature; server validation is the rule.
2. `submit` fires for every way of submitting: clicking the button, pressing Enter in a field, and assistive tech. A `click` handler misses Enter.
3. `aria-describedby` links an input to the element holding its message, so a screen reader reads the message when the field gets focus. `role="alert"` makes a region a live region, so text inserted into it is announced immediately.

</details>

## Go deeper (optional)
- [MDN: Client-side form validation](https://developer.mozilla.org/en-US/docs/Learn_web_development/Extensions/Forms/Form_validation)
- [MDN: FormData](https://developer.mozilla.org/en-US/docs/Web/API/FormData)
- [MDN: aria-invalid](https://developer.mozilla.org/en-US/docs/Web/Accessibility/ARIA/Reference/Attributes/aria-invalid)
- [W3C WAI: Forms tutorial, user notifications](https://www.w3.org/WAI/tutorials/forms/notifications/)

## Next
→ [005 · React components and state](../../2-intermediate/005-react-components-and-state/)
