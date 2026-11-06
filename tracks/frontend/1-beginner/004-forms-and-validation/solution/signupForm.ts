// Lesson 004: form state, client + server validation, accessible error messages.

export type SignupValues = { email: string; password: string; confirm: string };
export type Field = keyof SignupValues;
export type FieldErrors = Partial<Record<Field, string>>;

export const FIELDS: readonly Field[] = ["email", "password", "confirm"];

/** What the server returns. 422 bodies look like {"errors":[{"field":"email","message":"..."}]}. */
export type ServerResult =
  | { ok: true }
  | { ok: false; status: number; errors?: { field: string; message: string }[]; message?: string };

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

/**
 * Client-side checks: fast feedback only. The server must validate again.
 *   email:    required -> "Email is required"; format -> "Enter a valid email address"
 *   password: required -> "Password is required"; < 8 chars -> "Password must be at least 8 characters"
 *   confirm:  must equal password -> "Passwords do not match"
 */
export function validateSignup(v: SignupValues): FieldErrors {
  const errors: FieldErrors = {};
  const email = v.email.trim();
  if (!email) errors.email = "Email is required";
  else if (!EMAIL_RE.test(email)) errors.email = "Enter a valid email address";

  if (!v.password) errors.password = "Password is required";
  else if (v.password.length < 8) errors.password = "Password must be at least 8 characters";

  if (v.confirm !== v.password) errors.confirm = "Passwords do not match";
  return errors;
}

/**
 * Map a failed server result onto the form.
 * Errors for known fields go to `fields`; anything else (unknown field, no field list,
 * 5xx) becomes a single `formError` message.
 */
export function mapServerErrors(result: Extract<ServerResult, { ok: false }>): {
  fields: FieldErrors;
  formError?: string;
} {
  const fields: FieldErrors = {};
  const other: string[] = [];
  for (const e of result.errors ?? []) {
    if ((FIELDS as readonly string[]).includes(e.field)) fields[e.field as Field] = e.message;
    else other.push(e.message);
  }
  if (result.status >= 500) return { fields, formError: "Something went wrong on our side. Please try again." };
  if (other.length) return { fields, formError: other.join(" ") };
  if (Object.keys(fields).length === 0) return { fields, formError: result.message ?? "Sign-up failed." };
  return { fields };
}

/** Read the current values out of the form (given). */
export function readValues(form: HTMLFormElement): SignupValues {
  const data = new FormData(form);
  return {
    email: String(data.get("email") ?? ""),
    password: String(data.get("password") ?? ""),
    confirm: String(data.get("confirm") ?? ""),
  };
}

/**
 * Show errors accessibly. For each field:
 *   - set aria-invalid="true" on the input (or remove it when the field is valid)
 *   - put the message in the element with id `${field}-error` (empty string when valid);
 *     the input points at it with aria-describedby, so screen readers read it.
 * Put `formError` into #form-error (a role="alert" region), or clear it.
 * Then move focus to the first invalid field, in FIELDS order.
 */
export function showErrors(form: HTMLFormElement, errors: FieldErrors, formError?: string): void {
  let firstInvalid: HTMLInputElement | null = null;
  for (const field of FIELDS) {
    const input = form.querySelector<HTMLInputElement>(`[name="${field}"]`);
    const message = form.querySelector<HTMLElement>(`#${field}-error`);
    const error = errors[field];
    if (input) {
      if (error) input.setAttribute("aria-invalid", "true");
      else input.removeAttribute("aria-invalid");
      if (error && !firstInvalid) firstInvalid = input;
    }
    if (message) message.textContent = error ?? "";
  }
  const formErrorEl = form.querySelector<HTMLElement>("#form-error");
  if (formErrorEl) formErrorEl.textContent = formError ?? "";
  firstInvalid?.focus();
}

/**
 * Wire up the form:
 *   1. on submit: preventDefault (we send it ourselves)
 *   2. validate on the client; if there are errors, showErrors and stop (no request)
 *   3. otherwise clear errors, disable the submit button, call `submit(values)`
 *   4. on { ok: false }: show mapped server errors; on { ok: true }: call onSuccess
 *   5. always re-enable the button; ignore extra submits while one is in flight
 * Returns a function that removes the listener.
 */
export function bindSignupForm(
  form: HTMLFormElement,
  submit: (values: SignupValues) => Promise<ServerResult>,
  onSuccess: () => void = () => {},
): () => void {
  let inFlight = false;
  const button = form.querySelector<HTMLButtonElement>('button[type="submit"]');

  const onSubmit = async (event: SubmitEvent | Event) => {
    event.preventDefault();
    if (inFlight) return;

    const values = readValues(form);
    const errors = validateSignup(values);
    if (Object.keys(errors).length > 0) {
      showErrors(form, errors);
      return;
    }

    showErrors(form, {});
    inFlight = true;
    if (button) button.disabled = true;
    form.setAttribute("aria-busy", "true");
    try {
      const result = await submit(values);
      if (result.ok) {
        onSuccess();
      } else {
        const mapped = mapServerErrors(result);
        showErrors(form, mapped.fields, mapped.formError);
      }
    } catch {
      showErrors(form, {}, "Could not reach the server. Check your connection and try again.");
    } finally {
      inFlight = false;
      if (button) button.disabled = false;
      form.removeAttribute("aria-busy");
    }
  };

  form.addEventListener("submit", onSubmit);
  return () => form.removeEventListener("submit", onSubmit);
}
