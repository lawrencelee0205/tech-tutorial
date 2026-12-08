# 016 · Authorization: RBAC and Ownership

> Track: `backend` · Level: intermediate · Time: ~25 min

## Why it matters (2 min)
Lessons 014 and 015 answered "who are you?". This one answers "may you do *this*, to *that*?". Broken object level authorization (BOLA, also called IDOR) has been number 1 on the OWASP API Security Top 10 since the list began: a logged-in user changes `/invoices/42` to `/invoices/43` and reads someone else's data. No framework knows that invoice 43 belongs to another customer, so the check is yours to write, in every handler, and an AI assistant will happily generate an endpoint that loads by ID and forgets it. Spotting the missing check is a code review skill.

## Core concepts (8–10 min)

**Authn vs authz, and the three status codes.**

| Situation | Status | Why |
|---|---|---|
| No valid session or token | `401 Unauthorized` | "who are you?" failed (the name is historical; it means unauthenticated) |
| Known user, not allowed to do this kind of thing | `403 Forbidden` | e.g. a member calling `DELETE` |
| Object belongs to another tenant or user | `404 Not Found` | a 403 would confirm the ID exists; make it identical to a missing ID |

**Models, from simple to rich.**
- **ACL:** a list of who may access each object. Simple, hard to manage at scale.
- **RBAC:** users get roles, roles grant permissions. Code checks *permissions* (`Has(u, InvoiceDelete)`), never role names (`if role == "admin"`), so adding a role is a data change, not a code change.
- **ABAC / policy:** rules over attributes of the user, the resource and the environment (tenant, owner, amount, time, IP). Ownership and tenant checks are the everyday kind.
- **ReBAC:** permissions follow relationships ("editor of the folder that contains this doc"), as in Google Zanzibar and its open source descendants OpenFGA and SpiceDB. Policy engines like OPA and Cedar move the rules out of your code. Both are worth knowing exist; this lesson stays in plain Go.

**Where the checks live.** Two layers, because they need different information:

```
request ─► authn (014/015) ─► RequirePermission(InvoiceDelete) ─► handler: load invoice ─► Authorize(u, p, inv)
              401                     403 (function level)                      404 / 403 (object level)
```

Middleware can only see the user and the route; it cannot know who owns invoice 43 until something loads it. So the object-level check (OWASP API #1, BOLA) must sit in the handler or service, *after* the load. The route check alone protects against OWASP API #5, broken function level authorization (a member hitting an admin endpoint).

Keep the rules in one function, `Authorize(u, p, inv) error`, deny by default, and you can unit test the whole matrix and audit it in one place.

**Gotchas:**
- For lists, filter in the query: `SELECT ... WHERE tenant_id = $1 AND id = $2`, not "fetch all, then filter in Go". The query is the check, and it can't be forgotten in pagination or counts.
- Never take `owner_id`, `tenant_id` or `role` from the request body. Decoding the body into your model struct is *mass assignment*: the client moves the invoice to their tenant or makes themselves admin. Decode into a request struct with only the fields a client may change.
- Roles inside a long-lived JWT (lesson 015) stay valid after you revoke them. Keep tokens short-lived, or look permissions up per request.
- Log denials (user, permission, object ID). A burst of 404s from one user walking IDs is an attack in progress.

## Hands-on (10–15 min)
In `exercise/authz.go`, implement `Policy.Has`, `Policy.Authorize`, `WithUser`/`UserFrom`, `RequirePermission` and `InvoiceAPI.load` (the object-level check plus denial logging), and fix the mass assignment bug flagged in `update`. The rules: members read and write their own invoices, managers any invoice in their tenant, admins can also delete, and nobody crosses tenants.

```bash
cd tracks/backend
go test -race ./2-intermediate/016-authorization-rbac-and-ownership/exercise/
```

Done = `ok`. Stuck for 10+ minutes? Look at `solution/`. Then delete the tenant check from `Authorize` and see which tests catch it.

## Check yourself
1. Why can't `RequirePermission` middleware stop a member reading another member's invoice?
2. An admin of tenant `globex` requests `GET /invoices/inv-a`, which belongs to `acme`. Why 404 and not 403?
3. Your code says `if user.Role == "admin" || user.Role == "manager"` in five handlers. What's wrong, and what replaces it?

<details>
<summary>Answers</summary>

1. The middleware runs before the invoice is loaded, so it only knows "this user may read invoices", not who owns invoice 43. Ownership is a property of the object; the check must happen after the load, in the handler or service.
2. A 403 tells the caller "this ID exists, you just can't have it", which lets an attacker enumerate other tenants' IDs. For a caller outside the tenant, the object should not exist at all, so the response must match a truly missing ID byte for byte.
3. Role names are scattered through the code, so adding a role (say `auditor`) means editing every handler, and missing one is a bug. Check a permission instead (`pol.Has(u, InvoiceWrite)`) and keep the role-to-permission table in one place.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (authn vs authz and status codes, RBAC, ownership and tenants, where checks live, BOLA and mass assignment, beyond RBAC), each with a drill
- [OWASP API Security Top 10 (2023)](https://owasp.org/API-Security/editions/2023/en/0x11-t10/)
- [OWASP Authorization Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html)
- [Google Zanzibar paper](https://research.google/pubs/zanzibar-googles-consistent-global-authorization-system/)
- [OpenFGA](https://openfga.dev/) · [Open Policy Agent](https://www.openpolicyagent.org/) · [Cedar](https://www.cedarpolicy.com/)

## Next
→ [017 · OAuth 2.0 and OpenID Connect](../../3-advanced/017-oauth2-and-openid-connect/)
