// Package solution: authorization with roles, permissions, tenants and ownership.
package solution

import (
	"context"
	"encoding/json"
	"errors"
	"log/slog"
	"net/http"
	"slices"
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
func (pol Policy) Has(u User, p Permission) bool {
	for _, role := range u.Roles {
		if slices.Contains(pol[role], p) {
			return true
		}
	}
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
	if u.ID == "" || u.TenantID == "" {
		return ErrForbidden
	}
	if inv.TenantID != u.TenantID {
		return ErrNotFound
	}
	if !pol.Has(u, p) {
		return ErrForbidden
	}
	if inv.OwnerID != u.ID && !pol.Has(u, InvoiceAnyOwner) {
		return ErrForbidden
	}
	return nil
}

type userKey struct{}

// WithUser returns a copy of ctx carrying u. Authentication middleware calls it.
func WithUser(ctx context.Context, u User) context.Context {
	return context.WithValue(ctx, userKey{}, u)
}

// UserFrom returns the user stored by WithUser and whether there was one.
func UserFrom(ctx context.Context) (User, bool) {
	u, ok := ctx.Value(userKey{}).(User)
	return u, ok
}

// RequirePermission is a coarse, function-level check: 401 if no user is in the
// context, 403 if the user lacks p. It cannot check ownership: it hasn't loaded
// the object yet.
func RequirePermission(pol Policy, p Permission) func(http.Handler) http.Handler {
	return func(next http.Handler) http.Handler {
		return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			u, ok := UserFrom(r.Context())
			if !ok {
				http.Error(w, "unauthorized", http.StatusUnauthorized)
				return
			}
			if !pol.Has(u, p) {
				http.Error(w, "forbidden", http.StatusForbidden)
				return
			}
			next.ServeHTTP(w, r)
		})
	}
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
func (a *InvoiceAPI) load(w http.ResponseWriter, r *http.Request, p Permission) (Invoice, bool) {
	u, ok := UserFrom(r.Context())
	if !ok { // RequirePermission should have caught this; deny anyway
		http.Error(w, "unauthorized", http.StatusUnauthorized)
		return Invoice{}, false
	}
	id := r.PathValue("id")
	inv, found := a.Store.Get(id)
	err := ErrNotFound
	if found {
		err = a.Policy.Authorize(u, p, inv)
	}
	if err == nil {
		return inv, true
	}
	a.Logger.LogAttrs(r.Context(), slog.LevelWarn, "authz denied",
		slog.String("user_id", u.ID),
		slog.String("tenant_id", u.TenantID),
		slog.String("permission", string(p)),
		slog.String("invoice_id", id),
		slog.String("reason", err.Error()),
	)
	if errors.Is(err, ErrForbidden) {
		http.Error(w, "forbidden", http.StatusForbidden)
	} else {
		http.Error(w, "not found", http.StatusNotFound)
	}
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

// updateInvoiceRequest lists the only fields a client may change. Decoding into
// Invoice itself would let a client set owner_id or tenant_id (mass assignment).
type updateInvoiceRequest struct {
	AmountCents int64 `json:"amount_cents"`
}

func (a *InvoiceAPI) update(w http.ResponseWriter, r *http.Request) {
	inv, ok := a.load(w, r, InvoiceWrite)
	if !ok {
		return
	}
	var req updateInvoiceRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		http.Error(w, "bad request", http.StatusBadRequest)
		return
	}
	inv.AmountCents = req.AmountCents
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
