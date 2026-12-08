# 016 · Deep dive: Authorization, RBAC and Ownership

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/` you can check with `go test -race`.

Contents:
1. [Authn vs authz, and 401 vs 403 vs 404](#1-authn-vs-authz-and-401-vs-403-vs-404)
2. [RBAC: roles grant permissions](#2-rbac-roles-grant-permissions)
3. [Ownership and tenants](#3-ownership-and-tenants)
4. [Where checks live](#4-where-checks-live)
5. [BOLA, function level authz and mass assignment](#5-bola-function-level-authz-and-mass-assignment)
6. [Beyond RBAC: ABAC, ReBAC and policy engines](#6-beyond-rbac-abac-rebac-and-policy-engines)

---

## 1. Authn vs authz, and 401 vs 403 vs 404

### Two questions, two layers
Authentication (lessons 014 and 015) turns a cookie or token into a `User` and puts it in the context. Authorization reads that `User` and decides. Keeping them apart means you can swap sessions for JWTs, or add OAuth in lesson 017, without touching a single rule.

### Choosing the status code

| Code | Meaning | Body | Header |
|---|---|---|---|
| `401` | no valid credentials; retry after logging in | generic | `WWW-Authenticate: Bearer` for token APIs (RFC 9110 requires it) |
| `403` | authenticated, but not allowed | generic; don't say which permission is missing | |
| `404` | the object doesn't exist *for this caller* | identical to a real 404 | |

The 404 rule is about **existence leaks**. If `GET /invoices/43` answers 403 while `/invoices/9999` answers 404, an attacker learns which IDs are real, and sometimes which tenant uses them. Make the two responses identical: same status, same body, same headers, and ideally similar timing (both do one lookup).

The exercise uses 403 for a colleague's invoice in the *same* tenant: inside a company, invoice IDs show up in shared lists, so existence isn't secret and "you can't edit this" is a more helpful answer. That is a product decision; returning 404 there too is equally valid. GitHub returns 404 for private repositories you can't see.

### Deny by default
Every branch that isn't an explicit "yes" must be a "no". In Go that means `Authorize` ends with `return nil` only after every rule passed, a missing map key (unknown role) grants nothing, and a zero `User{}` is rejected before any comparison (otherwise `"" == ""` matches an invoice with an empty tenant).

**Drill:** make `RequirePermission` set `WWW-Authenticate: Bearer` on its 401 response, and extend the `"no user"` case in `TestRequirePermission` to assert the header. Then add a test that a 403 response body does not contain the permission name (`"invoice:delete"`).

---

## 2. RBAC: roles grant permissions

### The two tables
```
users ──(many-to-many)── roles ──(many-to-many)── permissions
alice      → member       member  → invoice:read, invoice:write
carol      → admin        admin   → invoice:read, invoice:write, invoice:delete, ...
```

In a database these are `user_roles(user_id, role)` and `role_permissions(role, permission)`. In the exercise, `Policy` is the second table and `User.Roles` the first.

### Check permissions, not roles
```go
if u.Role == "admin" { ... }            // role check: brittle
if pol.Has(u, InvoiceDelete) { ... }    // permission check: robust
```

A role is a bundle that changes as the business changes ("support can now issue refunds"). With permission checks, that change is one line in the policy table and zero lines in handlers. With role checks, you grep for every `"admin"` and hope.

### Naming and granularity
- Name permissions `resource:action` (`invoice:read`). They show up in logs and audit reports, so make them readable.
- Start coarse. A permission per endpoint is too fine to manage; one `admin` flag is too coarse to delegate.
- Roles can be tenant-scoped: alice may be `admin` in tenant A and `member` in tenant B. Then roles belong on the membership (`user_id, tenant_id, role`), not on the user.
- Role hierarchies ("admin inherits manager") are convenient but hide what a role really grants. Listing permissions explicitly, as `DefaultPolicy` does, is easier to audit.

**Drill:** add an `auditor` role to `DefaultPolicy` that can read any invoice in its tenant but never write or delete. It needs `InvoiceRead` and `InvoiceAnyOwner`. Add a row for an auditor to `TestAuthorizeMatrix` and convince yourself the rules still hold: `InvoiceAnyOwner` only widens *which* invoices, never *which actions*.

---

## 3. Ownership and tenants

### Three rules, in a fixed order
`Authorize` evaluates:

1. **Tenant:** `inv.TenantID != u.TenantID` → `ErrNotFound`. This runs first and no role overrides it, so even a tenant admin can't reach another tenant.
2. **Permission:** `!pol.Has(u, p)` → `ErrForbidden`.
3. **Ownership:** `inv.OwnerID != u.ID && !pol.Has(u, InvoiceAnyOwner)` → `ErrForbidden`.

The order matters: checking permission before tenant would turn "other tenant" into 403 for users who lack the permission, leaking existence again.

### Tenant isolation in the database
Multi-tenant SaaS usually shares tables and adds a `tenant_id` column. Make it impossible to forget:

```go
// Every query takes the tenant from the authenticated user, never from the URL or body.
row := db.QueryRowContext(ctx,
	`SELECT id, owner_id, amount_cents FROM invoices WHERE tenant_id = $1 AND id = $2`,
	u.TenantID, id)
```

Defence in depth options, from cheap to strong:
- A repository type constructed per request with the tenant ID baked in (`repo := invoices.ForTenant(u.TenantID)`), so no method can run without it.
- PostgreSQL row level security: `CREATE POLICY ... USING (tenant_id = current_setting('app.tenant_id'))`, set per transaction. The database enforces it even if a query forgets the `WHERE`.
- Separate schemas or databases per tenant for regulated customers.

### Lists
`GET /invoices` must filter in SQL. Fetching everything and filtering in Go leaks through counts, pagination cursors, and the one code path that forgot the filter, and it's slow. For members, the list query adds `AND owner_id = $2`.

**Drill:** add `func (s *InvoiceStore) List(tenantID, ownerID string) []Invoice` (empty `ownerID` means "any owner"), and a `GET /invoices` route whose handler calls `List(u.TenantID, "")` for users with `InvoiceAnyOwner` and `List(u.TenantID, u.ID)` otherwise. Test that alice sees only `inv-a`, bob sees `inv-a` and `inv-b`, and mallory sees only `inv-g`. Sort by ID so the test is deterministic.

---

## 4. Where checks live

### Two layers
| Check | Knows | Where | Catches |
|---|---|---|---|
| Function level | user, route | middleware (`RequirePermission`) | member calling `DELETE` (OWASP API #5) |
| Object level | user, the loaded object | handler or service, after the load | member reading another's invoice (OWASP API #1) |

The function-level check is a cheap early exit and documents intent at the route table. It is never enough on its own.

### Handler or service?
If HTTP is your only entry point, the handler (via a helper like `load`) is fine. Once a gRPC API, a job worker or an admin CLI calls the same logic, move the check into the service layer, so every caller passes through it:

```go
func (s *InvoiceService) Get(ctx context.Context, id string) (Invoice, error) {
	u, ok := UserFrom(ctx)
	if !ok {
		return Invoice{}, ErrUnauthenticated
	}
	inv, err := s.repo.Get(ctx, u.TenantID, id)
	if err != nil {
		return Invoice{}, err // includes not found
	}
	return inv, s.policy.Authorize(u, InvoiceRead, inv)
}
```

### One central `Authorize`
Rules scattered across handlers are untestable as a whole. A single function gives you a matrix test (role × action × object) like `TestAuthorizeMatrix`, one place for a security review, and one place to add logging or metrics. When a new endpoint appears, the review question is simply "does it call `Authorize`?".

### Log denials
Each denial is a structured line with user, tenant, permission, object ID and reason. Alert on rates, not single events: one user producing hundreds of 404s across sequential IDs is scanning. Don't log allowed requests at the same level; that's what the access log is for.

**Drill:** add a `Decisions` counter to `InvoiceAPI` (a `map[string]int` keyed by `"allow"`, `"forbidden"` and `"not_found"`, guarded by a `sync.Mutex`) that `load` increments on every decision. Write a test that performs one allowed GET, one 403 and two 404s, then asserts the counts. Run it with `-race`.

---

## 5. BOLA, function level authz and mass assignment

### BOLA / IDOR, concretely
```go
// Vulnerable: authenticated, but no object check.
mux.HandleFunc("GET /invoices/{id}", func(w http.ResponseWriter, r *http.Request) {
	inv, ok := store.Get(r.PathValue("id"))
	if !ok {
		http.NotFound(w, r)
		return
	}
	json.NewEncoder(w).Encode(inv) // any logged-in user, any invoice
})
```

The fix is one line (`Authorize` after the load) or, better, a query that can't return the wrong row (`WHERE tenant_id = $1 AND id = $2`). Random IDs (UUIDs) make guessing harder but are not authorization: IDs leak through URLs, logs, emails and referrer headers.

### Function level (OWASP API #5)
The classic is an admin endpoint hidden only by the UI: the button isn't shown, but `POST /admin/users/7/roles` works for anyone who finds it. Every route needs an explicit permission; a good habit is a test that walks the route table and fails if a route has no `RequirePermission`.

### Mass assignment (OWASP API #3, broken object property level authorization)
```go
json.NewDecoder(r.Body).Decode(&inv) // client sends {"owner_id":"mallory","tenant_id":"globex"}
```

`encoding/json` happily sets every exported field it finds. Decode into a request type with only the client-editable fields, then copy them over. The same applies to responses: encode a response type, so adding a `CostPriceCents` field to `Invoice` later doesn't silently expose it.

`DisallowUnknownFields()` on the decoder turns unexpected fields into a 400, which surfaces client bugs and attack attempts early.

**Drill:** call `dec.DisallowUnknownFields()` in `update` and change `TestUpdateIgnoresOwnerAndTenantInBody` to expect `400` for the body with `owner_id`, while asserting the stored invoice is unchanged (`AmountCents` still `1000`). Add a case where `{"amount_cents":1}` alone still returns 200.

---

## 6. Beyond RBAC: ABAC, ReBAC and policy engines

### ABAC
Attribute-based rules read attributes of the user, the resource and the environment: "managers may approve invoices under 10,000 in their own region during business hours". Ownership and tenant checks are already ABAC; RBAC is the special case where the only attribute is the role. In Go, ABAC rules are just more `if`s in `Authorize`, which is fine until the rule set grows past what one function can hold readably.

### ReBAC: Zanzibar and friends
Google Docs-style sharing ("anyone who can edit the parent folder can edit this doc") doesn't fit roles. Relationship-based access control stores tuples like `doc:readme#editor@user:alice` and `doc:readme#parent@folder:eng`, then answers "can alice edit readme?" by walking the graph. Google described its system in the Zanzibar paper (2019); OpenFGA, SpiceDB and Ory Keto implement the model as a service.

### Policy engines
OPA (Rego language) and Cedar (from AWS) move rules out of application code into policy files that are versioned, tested and evaluated by a library or sidecar. You send `{principal, action, resource, context}` and get allow or deny. They shine when many services share rules, or when security teams need to review policy without reading Go.

| Approach | Good for | Cost |
|---|---|---|
| RBAC + ownership in code (this lesson) | most apps | rules live with code |
| ABAC in code | a few extra attribute rules | `Authorize` grows |
| Policy engine (OPA, Cedar) | many services, central policy, audit | new language, deployment, latency |
| ReBAC service (OpenFGA, SpiceDB) | sharing, hierarchies, nested groups | data must be synced into it |

### Stale permissions
Whichever model you pick, decide how fast a revocation takes effect. Roles copied into a JWT (lesson 015) live until the token expires; roles read from the database per request take effect immediately. Short access tokens plus refresh, or a per-request lookup cached for seconds, are the usual compromise.

**Drill:** add an ABAC rule: members may write their own invoices only while `AmountCents` is below 100,000 (larger invoices need a manager). Change `Authorize` to return `ErrForbidden` for that case, then add matrix cases for alice writing her own small and large invoice and bob writing alice's large one.

---

## Further reading
- [OWASP API Security Top 10 (2023)](https://owasp.org/API-Security/editions/2023/en/0x11-t10/)
- [OWASP Authorization Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html)
- [OWASP Mass Assignment Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Mass_Assignment_Cheat_Sheet.html)
- [RFC 9110: 401 and 403](https://www.rfc-editor.org/rfc/rfc9110#name-401-unauthorized)
- [Zanzibar: Google's consistent, global authorization system](https://research.google/pubs/zanzibar-googles-consistent-global-authorization-system/)
- [PostgreSQL row security policies](https://www.postgresql.org/docs/current/ddl-rowsecurity.html)
- [OpenFGA](https://openfga.dev/) · [Open Policy Agent](https://www.openpolicyagent.org/) · [Cedar](https://www.cedarpolicy.com/)
- [Go blog: Routing enhancements for Go 1.22](https://go.dev/blog/routing-enhancements)

Back to [the lesson](README.md).
