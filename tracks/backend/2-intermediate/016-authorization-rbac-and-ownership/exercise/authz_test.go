package exercise

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

var (
	alice   = User{ID: "alice", TenantID: "acme", Roles: []string{"member"}}
	bob     = User{ID: "bob", TenantID: "acme", Roles: []string{"manager"}}
	carol   = User{ID: "carol", TenantID: "acme", Roles: []string{"admin"}}
	intern  = User{ID: "ivan", TenantID: "acme", Roles: []string{"intern"}} // unknown role
	mallory = User{ID: "mallory", TenantID: "globex", Roles: []string{"admin"}}
)

func TestHas(t *testing.T) {
	pol := DefaultPolicy()
	tests := []struct {
		name string
		u    User
		p    Permission
		want bool
	}{
		{"member reads", alice, InvoiceRead, true},
		{"member cannot delete", alice, InvoiceDelete, false},
		{"member cannot admin users", alice, UserAdmin, false},
		{"admin deletes", carol, InvoiceDelete, true},
		{"unknown role grants nothing", intern, InvoiceRead, false},
		{"no roles grants nothing", User{ID: "x", TenantID: "acme"}, InvoiceRead, false},
		{"any role is enough", User{ID: "x", TenantID: "acme", Roles: []string{"intern", "admin"}}, UserAdmin, true},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if got := pol.Has(tt.u, tt.p); got != tt.want {
				t.Errorf("Has(%v, %s) = %v, want %v", tt.u.Roles, tt.p, got, tt.want)
			}
		})
	}
}

// The policy matrix: role x action x which invoice. nil means allowed.
func TestAuthorizeMatrix(t *testing.T) {
	pol := DefaultPolicy()
	own := func(u User) Invoice { return Invoice{ID: "own", TenantID: u.TenantID, OwnerID: u.ID} }
	colleague := Invoice{ID: "col", TenantID: "acme", OwnerID: "someone-else"}
	foreign := Invoice{ID: "for", TenantID: "globex", OwnerID: "mallory"}

	type row struct {
		u                User
		ownR, ownW, ownD error
		colR, colW, colD error
		forR, forW, forD error
	}
	F, N := ErrForbidden, ErrNotFound
	rows := []row{
		{alice, nil, nil, F, F, F, F, N, N, N},
		{bob, nil, nil, F, nil, nil, F, N, N, N},
		{carol, nil, nil, nil, nil, nil, nil, N, N, N},
		{intern, F, F, F, F, F, F, N, N, N},
	}
	for _, r := range rows {
		cases := []struct {
			what string
			p    Permission
			inv  Invoice
			want error
		}{
			{"read own", InvoiceRead, own(r.u), r.ownR},
			{"write own", InvoiceWrite, own(r.u), r.ownW},
			{"delete own", InvoiceDelete, own(r.u), r.ownD},
			{"read colleague's", InvoiceRead, colleague, r.colR},
			{"write colleague's", InvoiceWrite, colleague, r.colW},
			{"delete colleague's", InvoiceDelete, colleague, r.colD},
			{"read other tenant's", InvoiceRead, foreign, r.forR},
			{"write other tenant's", InvoiceWrite, foreign, r.forW},
			{"delete other tenant's", InvoiceDelete, foreign, r.forD},
		}
		for _, c := range cases {
			t.Run(r.u.Roles[0]+"/"+c.what, func(t *testing.T) {
				got := pol.Authorize(r.u, c.p, c.inv)
				if !errors.Is(got, c.want) || (c.want == nil && got != nil) {
					t.Errorf("Authorize(%s, %s, %s) = %v, want %v", r.u.ID, c.p, c.inv.ID, got, c.want)
				}
			})
		}
	}
}

func TestAuthorizeDeniesByDefault(t *testing.T) {
	pol := DefaultPolicy()
	// A zero User must never be allowed, even against a zero Invoice.
	if err := pol.Authorize(User{}, InvoiceRead, Invoice{}); err == nil {
		t.Fatal("zero User was allowed")
	}
	// An empty policy grants nothing to anyone.
	if err := (Policy{}).Authorize(carol, InvoiceRead, Invoice{ID: "1", TenantID: "acme", OwnerID: "carol"}); !errors.Is(err, ErrForbidden) {
		t.Fatalf("empty policy: err = %v, want ErrForbidden", err)
	}
}

func TestUserContext(t *testing.T) {
	if _, ok := UserFrom(context.Background()); ok {
		t.Fatal("UserFrom on an empty context reported a user")
	}
	u, ok := UserFrom(WithUser(context.Background(), alice))
	if !ok || u.ID != "alice" || u.TenantID != "acme" {
		t.Fatalf("UserFrom = %+v, %v; want alice, true", u, ok)
	}
}

// as attaches u to the request, standing in for the session/JWT middleware.
func as(r *http.Request, u User) *http.Request {
	return r.WithContext(WithUser(r.Context(), u))
}

func TestRequirePermission(t *testing.T) {
	ok := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(http.StatusOK) })
	h := RequirePermission(DefaultPolicy(), InvoiceDelete)(ok)

	tests := []struct {
		name string
		req  *http.Request
		want int
	}{
		{"no user", httptest.NewRequest("DELETE", "/invoices/1", nil), http.StatusUnauthorized},
		{"member lacks permission", as(httptest.NewRequest("DELETE", "/invoices/1", nil), alice), http.StatusForbidden},
		{"unknown role", as(httptest.NewRequest("DELETE", "/invoices/1", nil), intern), http.StatusForbidden},
		{"admin has permission", as(httptest.NewRequest("DELETE", "/invoices/1", nil), carol), http.StatusOK},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			rec := httptest.NewRecorder()
			h.ServeHTTP(rec, tt.req)
			if rec.Code != tt.want {
				t.Errorf("status = %d, want %d", rec.Code, tt.want)
			}
		})
	}
}

func newAPI(buf *bytes.Buffer) *InvoiceAPI {
	return &InvoiceAPI{
		Policy: DefaultPolicy(),
		Store: NewInvoiceStore(
			Invoice{ID: "inv-a", TenantID: "acme", OwnerID: "alice", AmountCents: 1000},
			Invoice{ID: "inv-b", TenantID: "acme", OwnerID: "bob", AmountCents: 2000},
			Invoice{ID: "inv-g", TenantID: "globex", OwnerID: "mallory", AmountCents: 9000},
		),
		Logger: slog.New(slog.NewJSONHandler(buf, nil)),
	}
}

func do(h http.Handler, method, path, body string, u *User) *httptest.ResponseRecorder {
	var req *http.Request
	if body == "" {
		req = httptest.NewRequest(method, path, nil)
	} else {
		req = httptest.NewRequest(method, path, strings.NewReader(body))
	}
	if u != nil {
		req = as(req, *u)
	}
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, req)
	return rec
}

func TestHandlerStatuses(t *testing.T) {
	var buf bytes.Buffer
	h := newAPI(&buf).Routes()
	tests := []struct {
		name         string
		method, path string
		body         string
		u            *User
		want         int
	}{
		{"no user", "GET", "/invoices/inv-a", "", nil, http.StatusUnauthorized},
		{"member reads own", "GET", "/invoices/inv-a", "", &alice, http.StatusOK},
		{"member reads colleague's", "GET", "/invoices/inv-b", "", &alice, http.StatusForbidden},
		{"member writes colleague's", "PUT", "/invoices/inv-b", `{"amount_cents":1}`, &alice, http.StatusForbidden},
		{"manager writes colleague's", "PUT", "/invoices/inv-a", `{"amount_cents":1500}`, &bob, http.StatusOK},
		{"member deletes own", "DELETE", "/invoices/inv-a", "", &alice, http.StatusForbidden},
		{"admin reads other tenant", "GET", "/invoices/inv-a", "", &mallory, http.StatusNotFound},
		{"admin deletes other tenant", "DELETE", "/invoices/inv-a", "", &mallory, http.StatusNotFound},
		{"nonexistent", "GET", "/invoices/nope", "", &alice, http.StatusNotFound},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if rec := do(h, tt.method, tt.path, tt.body, tt.u); rec.Code != tt.want {
				t.Errorf("%s %s = %d, want %d (body %q)", tt.method, tt.path, rec.Code, tt.want, rec.Body.String())
			}
		})
	}
}

// BOLA: another tenant's invoice must look exactly like one that doesn't exist.
func TestOtherTenantLooksLikeMissing(t *testing.T) {
	var buf bytes.Buffer
	h := newAPI(&buf).Routes()
	foreign := do(h, "GET", "/invoices/inv-a", "", &mallory)
	missing := do(h, "GET", "/invoices/does-not-exist", "", &mallory)
	if foreign.Code != http.StatusNotFound || foreign.Code != missing.Code || foreign.Body.String() != missing.Body.String() {
		t.Fatalf("other tenant: %d %q; missing: %d %q; want identical 404s",
			foreign.Code, foreign.Body.String(), missing.Code, missing.Body.String())
	}
	if strings.Contains(foreign.Body.String(), "1000") {
		t.Fatal("response leaked the invoice")
	}
}

func TestDeniedRequestsAreLogged(t *testing.T) {
	var buf bytes.Buffer
	h := newAPI(&buf).Routes()
	do(h, "PUT", "/invoices/inv-b", `{"amount_cents":1}`, &alice)

	var entry map[string]any
	for _, line := range strings.Split(strings.TrimSpace(buf.String()), "\n") {
		var m map[string]any
		if json.Unmarshal([]byte(line), &m) == nil && m["msg"] == "authz denied" {
			entry = m
		}
	}
	if entry == nil {
		t.Fatalf("no \"authz denied\" log line, got %q", buf.String())
	}
	for k, want := range map[string]any{"user_id": "alice", "permission": string(InvoiceWrite), "invoice_id": "inv-b"} {
		if entry[k] != want {
			t.Errorf("log %s = %v, want %v", k, entry[k], want)
		}
	}
}

func TestUpdateIgnoresOwnerAndTenantInBody(t *testing.T) {
	var buf bytes.Buffer
	api := newAPI(&buf)
	h := api.Routes()
	rec := do(h, "PUT", "/invoices/inv-a",
		`{"amount_cents":1,"owner_id":"mallory","tenant_id":"globex"}`, &alice)
	if rec.Code != http.StatusOK {
		t.Fatalf("status = %d, want 200", rec.Code)
	}
	got, _ := api.Store.Get("inv-a")
	if got.AmountCents != 1 {
		t.Errorf("amount = %d, want 1", got.AmountCents)
	}
	if got.OwnerID != "alice" || got.TenantID != "acme" {
		t.Fatalf("mass assignment: owner %q tenant %q; want alice, acme", got.OwnerID, got.TenantID)
	}
}

func TestAdminDeletesWithinTenant(t *testing.T) {
	var buf bytes.Buffer
	h := newAPI(&buf).Routes()
	if rec := do(h, "DELETE", "/invoices/inv-b", "", &carol); rec.Code != http.StatusNoContent {
		t.Fatalf("delete = %d, want 204", rec.Code)
	}
	if rec := do(h, "GET", "/invoices/inv-b", "", &carol); rec.Code != http.StatusNotFound {
		t.Fatalf("get after delete = %d, want 404", rec.Code)
	}
}
