// Package exercise: authorization with roles, permissions, tenants and ownership.
package exercise

import (
	"context"
	"encoding/json"
	"errors"
	"log/slog"
	"net/http"
	"sync"
)

// User is the authenticated caller. Lessons 014 and 015 showed how it gets into
// the request context; this lesson decides what it may do.
type User struct {
	ID       string
	TenantID string
	Roles    []string
}

// Permission is one thing a user may do. Code checks permissions, never role names.
type Permission string

const (
	InvoiceRead   Permission = "invoice:read"
	InvoiceWrite  Permission = "invoice:write"
	InvoiceDelete Permission = "invoice:delete"
	// InvoiceAnyOwner lifts the ownership rule: the user may act on any invoice
	// in their own tenant, not just the ones they own. It never crosses tenants.
	InvoiceAnyOwner Permission = "invoice:any-owner"
	UserAdmin       Permission = "user:admin"
)

// Sentinel errors returned by Authorize. Handlers map them to 403 and 404.
var (
	ErrForbidden = errors.New("forbidden")
	ErrNotFound  = errors.New("not found")
)

// Policy maps a role name to the permissions it grants.
type Policy map[string][]Permission

// DefaultPolicy is the role table used by the examples and tests.
func DefaultPolicy() Policy {
	return Policy{
		"member":  {InvoiceRead, InvoiceWrite},
		"manager": {InvoiceRead, InvoiceWrite, InvoiceAnyOwner},
		"admin":   {InvoiceRead, InvoiceWrite, InvoiceDelete, InvoiceAnyOwner, UserAdmin},
	}
}

// Has reports whether any of u's roles grants p. Unknown roles grant nothing.
// Hint: loop over u.Roles; slices.Contains(pol[role], p). A missing map key
// gives a nil slice, which contains nothing: deny by default for free.
func (pol Policy) Has(u User, p Permission) bool {
	// TODO
	return false
}

// Invoice is the resource being protected.
type Invoice struct {
	ID          string `json:"id"`
	TenantID    string `json:"tenant_id"`
	OwnerID     string `json:"owner_id"`
	AmountCents int64  `json:"amount_cents"`
}

// Authorize is the single place that decides whether u may do p to inv.
// Rules, in order (deny by default):
//  1. A user without an ID or tenant is denied (ErrForbidden).
//  2. Another tenant's invoice does not exist for u (ErrNotFound), whatever u's roles.
//  3. u must hold permission p (ErrForbidden).
//  4. u must own inv, unless u holds InvoiceAnyOwner (ErrForbidden).
func (pol Policy) Authorize(u User, p Permission, inv Invoice) error {
	// TODO
	return nil
}

type userKey struct{}

// WithUser returns a copy of ctx carrying u. Authentication middleware calls it.
// Hint: context.WithValue with the unexported userKey{} (same pattern as 007).
func WithUser(ctx context.Context, u User) context.Context {
	// TODO
	return ctx
}

// UserFrom returns the user stored by WithUser and whether there was one.
// Hint: comma-ok type assertion, so a missing value is (User{}, false), not a panic.
func UserFrom(ctx context.Context) (User, bool) {
	// TODO
	return User{}, false
}

// RequirePermission is a coarse, function-level check: 401 if no user is in the
// context, 403 if the user lacks p. It cannot check ownership: it hasn't loaded
// the object yet.
// Hint: same shape as the middleware in 007. Don't forget to return after http.Error.
func RequirePermission(pol Policy, p Permission) func(http.Handler) http.Handler {
	// TODO
	return func(next http.Handler) http.Handler { return next }
}

// InvoiceStore is a goroutine-safe in-memory stand-in for a database table.
type InvoiceStore struct {
	mu sync.Mutex
	m  map[string]Invoice
}

// NewInvoiceStore returns a store holding invs.
func NewInvoiceStore(invs ...Invoice) *InvoiceStore {
	s := &InvoiceStore{m: make(map[string]Invoice)}
	for _, inv := range invs {
		s.m[inv.ID] = inv
	}
	return s
}

func (s *InvoiceStore) Get(id string) (Invoice, bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	inv, ok := s.m[id]
	return inv, ok
}

func (s *InvoiceStore) Put(inv Invoice) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.m[inv.ID] = inv
}

func (s *InvoiceStore) Delete(id string) {
	s.mu.Lock()
	defer s.mu.Unlock()
	delete(s.m, id)
}

// InvoiceAPI serves /invoices/{id}. Authentication happens outside it: requests
// arrive with a User in the context (or without one, which means 401).
type InvoiceAPI struct {
	Policy Policy
	Store  *InvoiceStore
	Logger *slog.Logger
}

// Routes wires each method to a coarse permission check plus its handler.
func (a *InvoiceAPI) Routes() http.Handler {
	mux := http.NewServeMux()
	mux.Handle("GET /invoices/{id}", RequirePermission(a.Policy, InvoiceRead)(http.HandlerFunc(a.get)))
	mux.Handle("PUT /invoices/{id}", RequirePermission(a.Policy, InvoiceWrite)(http.HandlerFunc(a.update)))
	mux.Handle("DELETE /invoices/{id}", RequirePermission(a.Policy, InvoiceDelete)(http.HandlerFunc(a.delete)))
	return mux
}

// load is the object-level check. It fetches the invoice named in the path and
// runs Authorize. On failure it logs the denial, writes 404 or 403 and returns
// false. A missing invoice and another tenant's invoice get the same 404.
//
// Steps:
//  1. u, ok := UserFrom(r.Context()); no user means 401 (defence in depth).
//  2. id := r.PathValue("id"); inv, found := a.Store.Get(id).
//  3. err := ErrNotFound if !found, else a.Policy.Authorize(u, p, inv).
//  4. On error: a.Logger.LogAttrs(..., slog.LevelWarn, "authz denied", with
//     user_id, tenant_id, permission, invoice_id, reason), then
//     http.Error(w, "forbidden", 403) for ErrForbidden, else http.Error(w, "not found", 404).
func (a *InvoiceAPI) load(w http.ResponseWriter, r *http.Request, p Permission) (Invoice, bool) {
	// TODO
	return Invoice{}, false
}

func (a *InvoiceAPI) get(w http.ResponseWriter, r *http.Request) {
	inv, ok := a.load(w, r, InvoiceRead)
	if !ok {
		return
	}
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(inv)
}

func (a *InvoiceAPI) update(w http.ResponseWriter, r *http.Request) {
	inv, ok := a.load(w, r, InvoiceWrite)
	if !ok {
		return
	}
	// TODO: this is a mass assignment bug. Decoding straight into the loaded
	// Invoice lets a client send "owner_id" or "tenant_id" and move the invoice.
	// Decode into a request struct holding only amount_cents, then copy it over.
	if err := json.NewDecoder(r.Body).Decode(&inv); err != nil {
		http.Error(w, "bad request", http.StatusBadRequest)
		return
	}
	a.Store.Put(inv)
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(inv)
}

func (a *InvoiceAPI) delete(w http.ResponseWriter, r *http.Request) {
	inv, ok := a.load(w, r, InvoiceDelete)
	if !ok {
		return
	}
	a.Store.Delete(inv.ID)
	w.WriteHeader(http.StatusNoContent)
}
