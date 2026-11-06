import { TARGET } from "../../load";
import type { ServerResult, SignupValues } from "./solution/signupForm";

const m: typeof import("./solution/signupForm") = await import(`./${TARGET}/signupForm.ts`);

const valid: SignupValues = { email: "ada@example.com", password: "correct horse", confirm: "correct horse" };

// The markup the code is written against. Note: label[for], aria-describedby, role="alert", novalidate.
const FORM_HTML = `
  <form novalidate>
    <div id="form-error" role="alert"></div>
    <label for="email">Email</label>
    <input id="email" name="email" type="email" autocomplete="email" aria-describedby="email-error">
    <p id="email-error"></p>
    <label for="password">Password</label>
    <input id="password" name="password" type="password" autocomplete="new-password" aria-describedby="password-error">
    <p id="password-error"></p>
    <label for="confirm">Confirm password</label>
    <input id="confirm" name="confirm" type="password" autocomplete="new-password" aria-describedby="confirm-error">
    <p id="confirm-error"></p>
    <button type="submit">Sign up</button>
  </form>`;

function setup() {
  document.body.innerHTML = FORM_HTML; // fine here: fixed markup we wrote, not user data
  const form = document.querySelector("form")!;
  const input = (name: string) => form.querySelector<HTMLInputElement>(`[name="${name}"]`)!;
  const fill = (v: Partial<SignupValues>) => {
    for (const [k, val] of Object.entries(v)) input(k).value = val;
  };
  const submitForm = () => {
    const event = new Event("submit", { bubbles: true, cancelable: true });
    form.dispatchEvent(event);
    return event;
  };
  return { form, input, fill, submitForm, button: form.querySelector("button")! };
}

describe("validateSignup", () => {
  test("valid input has no errors", () => {
    expect(m.validateSignup(valid)).toEqual({});
  });

  test("reports each problem with a specific message", () => {
    expect(m.validateSignup({ email: "", password: "", confirm: "" })).toEqual({
      email: "Email is required",
      password: "Password is required",
    });
    expect(m.validateSignup({ email: "nope", password: "short", confirm: "other" })).toEqual({
      email: "Enter a valid email address",
      password: "Password must be at least 8 characters",
      confirm: "Passwords do not match",
    });
  });
});

describe("mapServerErrors", () => {
  test("known fields go to fields", () => {
    expect(m.mapServerErrors({ ok: false, status: 422, errors: [{ field: "email", message: "Email is taken" }] })).toEqual({
      fields: { email: "Email is taken" },
    });
  });

  test("unknown fields and messages become a form-level error", () => {
    const r = m.mapServerErrors({ ok: false, status: 422, errors: [{ field: "captcha", message: "Captcha failed" }] });
    expect(r.formError).toBe("Captcha failed");
    expect(m.mapServerErrors({ ok: false, status: 429, message: "Too many attempts" }).formError).toBe("Too many attempts");
  });

  test("5xx shows a generic message, never server internals", () => {
    const r = m.mapServerErrors({ ok: false, status: 500, message: "pq: duplicate key value violates constraint" });
    expect(r.formError).toBe("Something went wrong on our side. Please try again.");
  });
});

describe("showErrors", () => {
  test("marks invalid inputs, fills messages and focuses the first invalid field", () => {
    const { form, input } = setup();
    m.showErrors(form, { password: "Too short", confirm: "No match" });
    expect(input("email")).not.toHaveAttribute("aria-invalid");
    expect(input("password")).toHaveAttribute("aria-invalid", "true");
    expect(input("password")).toHaveAccessibleDescription("Too short");
    expect(input("confirm")).toHaveAccessibleDescription("No match");
    expect(document.activeElement).toBe(input("password"));
  });

  test("clears previous errors", () => {
    const { form, input } = setup();
    m.showErrors(form, { email: "Bad" }, "Oops");
    m.showErrors(form, {});
    expect(input("email")).not.toHaveAttribute("aria-invalid");
    expect(form.querySelector("#email-error")).toHaveTextContent("");
    expect(form.querySelector("#form-error")).toHaveTextContent("");
  });
});

describe("bindSignupForm", () => {
  test("prevents the native submit and does not call the server when invalid", () => {
    const { form, fill, submitForm, input } = setup();
    const submit = vi.fn<(v: SignupValues) => Promise<ServerResult>>();
    m.bindSignupForm(form, submit);
    fill({ email: "bad" });
    const event = submitForm();
    expect(event.defaultPrevented).toBe(true);
    expect(submit).not.toHaveBeenCalled();
    expect(input("email")).toHaveAttribute("aria-invalid", "true");
  });

  test("submits valid values, disables the button meanwhile, calls onSuccess", async () => {
    const { form, fill, submitForm, button } = setup();
    let resolve!: (r: ServerResult) => void;
    const submit = vi.fn(() => new Promise<ServerResult>((r) => (resolve = r)));
    const onSuccess = vi.fn();
    m.bindSignupForm(form, submit, onSuccess);

    fill(valid);
    submitForm();
    expect(submit).toHaveBeenCalledWith(valid);
    expect(button).toBeDisabled();

    submitForm(); // double submit while in flight is ignored
    expect(submit).toHaveBeenCalledTimes(1);

    resolve({ ok: true });
    await vi.waitFor(() => expect(onSuccess).toHaveBeenCalled());
    expect(button).toBeEnabled();
  });

  test("shows server-side field errors", async () => {
    const { form, fill, submitForm, input } = setup();
    m.bindSignupForm(form, async () => ({ ok: false, status: 422, errors: [{ field: "email", message: "Email is taken" }] }));
    fill(valid);
    submitForm();
    await vi.waitFor(() => expect(input("email")).toHaveAccessibleDescription("Email is taken"));
    expect(document.activeElement).toBe(input("email"));
  });

  test("shows a form-level error when the request itself fails, and re-enables", async () => {
    const { form, fill, submitForm, button } = setup();
    m.bindSignupForm(form, async () => {
      throw new TypeError("Failed to fetch");
    });
    fill(valid);
    submitForm();
    await vi.waitFor(() => expect(form.querySelector('[role="alert"]')).toHaveTextContent(/could not reach the server/i));
    expect(button).toBeEnabled();
  });
});
