// Lesson 004: form state, client + server validation, accessible error messages.

export type SignupValues = { email: string; password: string; confirm: string };
export type Field = keyof SignupValues;
export type FieldErrors = Partial<Record<Field, string>>;

export const FIELDS: readonly Field[] = ["email", "password", "confirm"];

/** What the server returns. 422 bodies look like {"errors":[{"field":"email","message":"..."}]}. */
export type ServerResult =
  | { ok: true }
  | { ok: false; status: number; errors?: { field: string; message: string }[]; message?: string };

/**
 * Client-side checks: fast feedback only. The server must validate again.
 *   email:    required -> "Email is required"; format -> "Enter a valid email address"
 *   password: required -> "Password is required"; < 8 chars -> "Password must be at least 8 characters"
 *   confirm:  must equal password -> "Passwords do not match"
 */
export function validateSignup(v: SignupValues): FieldErrors {
  // TODO: return an object with a message per invalid field (omit valid fields).
  // Trim the email; a simple /^[^\s@]+@[^\s@]+\.[^\s@]+$/ check is plenty.
  void v;
  throw new Error("TODO: validateSignup");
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
  // TODO:
  // - loop result.errors ?? []: FIELDS.includes(e.field) -> fields[e.field] = e.message,
  //   otherwise collect the message for formError.
  // - status >= 500 -> formError "Something went wrong on our side. Please try again."
  // - unknown-field messages -> formError = those messages joined with " "
  // - no field errors at all -> formError = result.message ?? "Sign-up failed."
  void result;
  throw new Error("TODO: mapServerErrors");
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
  // TODO: form.querySelector<HTMLInputElement>(`[name="${field}"]`) and
  // form.querySelector(`#${field}-error`) for each field; setAttribute/removeAttribute
  // "aria-invalid"; set textContent; finally firstInvalid?.focus().
  void form;
  void errors;
  void formError;
  throw new Error("TODO: showErrors");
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
  // TODO: keep an `inFlight` flag in this closure. In the async submit listener use
  // try { await submit(...) } catch { form-level "Could not reach the server..." }
  // finally { re-enable }. Also set form aria-busy="true" while in flight (optional).
  void form;
  void submit;
  void onSuccess;
  throw new Error("TODO: bindSignupForm");
}
