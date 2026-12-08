package solution

import (
	"crypto/tls"
	"net/http"
	"net/http/httptest"
	"slices"
	"strings"
	"testing"
	"time"
)

// ok is a handler that records whether it ran and answers 200 "ok".
func ok(called *bool) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		*called = true
		_, _ = w.Write([]byte("ok"))
	})
}

func serve(h http.Handler, req *http.Request) *httptest.ResponseRecorder {
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, req)
	return rec
}

func hasVary(h http.Header, want string) bool {
	for _, v := range h.Values("Vary") {
		for _, part := range strings.Split(v, ",") {
			if strings.EqualFold(strings.TrimSpace(part), want) {
				return true
			}
		}
	}
	return false
}

func TestSecurityHeadersDefaults(t *testing.T) {
	var called bool
	rec := serve(SecurityHeaders(HeadersConfig{})(ok(&called)), httptest.NewRequest("GET", "/", nil))
	if !called {
		t.Fatal("next was not called")
	}
	for k, want := range map[string]string{
		"Content-Security-Policy":    DefaultCSP,
		"X-Content-Type-Options":     "nosniff",
		"Referrer-Policy":            DefaultReferrerPolicy,
		"Cross-Origin-Opener-Policy": "same-origin",
	} {
		if got := rec.Header().Get(k); got != want {
			t.Errorf("%s = %q, want %q", k, got, want)
		}
	}
}

func TestSecurityHeadersCustom(t *testing.T) {
	var called bool
	cfg := HeadersConfig{CSP: "default-src 'none'", ReferrerPolicy: "no-referrer"}
	rec := serve(SecurityHeaders(cfg)(ok(&called)), httptest.NewRequest("GET", "/", nil))
	if got := rec.Header().Get("Content-Security-Policy"); got != "default-src 'none'" {
		t.Errorf("CSP = %q, want the configured policy", got)
	}
	if got := rec.Header().Get("Referrer-Policy"); got != "no-referrer" {
		t.Errorf("Referrer-Policy = %q, want no-referrer", got)
	}
}

func TestHSTS(t *testing.T) {
	cfg := HeadersConfig{HSTSMaxAge: 2 * time.Hour, HSTSIncludeSubdomains: true}
	const want = "max-age=7200; includeSubDomains"

	tlsReq := httptest.NewRequest("GET", "/", nil)
	tlsReq.TLS = &tls.ConnectionState{}

	proxyReq := httptest.NewRequest("GET", "/", nil)
	proxyReq.Header.Set("X-Forwarded-Proto", "https")

	tests := []struct {
		name       string
		req        *http.Request
		trustProxy bool
		want       string
	}{
		{"plain http", httptest.NewRequest("GET", "/", nil), false, ""},
		{"direct tls", tlsReq, false, want},
		{"trusted proxy says https", proxyReq, true, want},
		{"untrusted proxy header", proxyReq, false, ""},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			c := cfg
			c.TrustProxy = tt.trustProxy
			var called bool
			rec := serve(SecurityHeaders(c)(ok(&called)), tt.req)
			if got := rec.Header().Get("Strict-Transport-Security"); got != tt.want {
				t.Fatalf("Strict-Transport-Security = %q, want %q", got, tt.want)
			}
		})
	}
}

func TestHSTSDefaultAndPreload(t *testing.T) {
	req := httptest.NewRequest("GET", "/", nil)
	req.TLS = &tls.ConnectionState{}
	var called bool
	rec := serve(SecurityHeaders(HeadersConfig{HSTSPreload: true})(ok(&called)), req)
	if got, want := rec.Header().Get("Strict-Transport-Security"), "max-age=31536000; preload"; got != want {
		t.Fatalf("Strict-Transport-Security = %q, want %q", got, want)
	}
}

var corsCfg = CORSConfig{
	AllowedOrigins: []string{"https://app.example.com", "http://localhost:3000"},
	AllowedMethods: []string{"GET", "POST", "DELETE"},
	AllowedHeaders: []string{"Content-Type", "Authorization"},
	MaxAge:         10 * time.Minute,
}

func corsReq(method, origin string) *http.Request {
	req := httptest.NewRequest(method, "/api/orders", nil)
	if origin != "" {
		req.Header.Set("Origin", origin)
	}
	return req
}

func TestCORSAllowedOrigin(t *testing.T) {
	var called bool
	rec := serve(CORS(corsCfg)(ok(&called)), corsReq("GET", "https://app.example.com"))
	if !called || rec.Body.String() != "ok" {
		t.Fatal("allowed request did not reach the handler")
	}
	if got := rec.Header().Get("Access-Control-Allow-Origin"); got != "https://app.example.com" {
		t.Fatalf("Access-Control-Allow-Origin = %q, want the request origin", got)
	}
	if got := rec.Header().Get("Access-Control-Allow-Credentials"); got != "" {
		t.Fatalf("Access-Control-Allow-Credentials = %q, want none (not configured)", got)
	}
	if !hasVary(rec.Header(), "Origin") {
		t.Fatalf("Vary = %q, want it to include Origin", rec.Header().Values("Vary"))
	}
}

func TestCORSRejectsLookalikeOrigins(t *testing.T) {
	for _, origin := range []string{
		"https://evil.example.com",
		"https://app.example.com.attacker.io", // prefix match trick
		"https://evilapp.example.com",         // suffix match trick
		"http://app.example.com",              // wrong scheme
		"https://app.example.com:8443",        // wrong port
		"null",                                // sandboxed iframes, file:// pages
		"*",
	} {
		t.Run(origin, func(t *testing.T) {
			var called bool
			rec := serve(CORS(corsCfg)(ok(&called)), corsReq("GET", origin))
			if got := rec.Header().Get("Access-Control-Allow-Origin"); got != "" {
				t.Fatalf("Access-Control-Allow-Origin = %q, want none", got)
			}
			if !called {
				t.Fatal("a simple request from a disallowed origin must still reach the handler (CORS is enforced by the browser)")
			}
			if !hasVary(rec.Header(), "Origin") {
				t.Fatal("Vary: Origin missing")
			}
		})
	}
}

func TestCORSNoOriginPassesThrough(t *testing.T) {
	var called bool
	rec := serve(CORS(corsCfg)(ok(&called)), corsReq("GET", ""))
	if !called || rec.Code != http.StatusOK {
		t.Fatalf("non-CORS request: called=%v status=%d, want handler called with 200", called, rec.Code)
	}
	if got := rec.Header().Get("Access-Control-Allow-Origin"); got != "" {
		t.Fatalf("Access-Control-Allow-Origin = %q, want none", got)
	}
	if !hasVary(rec.Header(), "Origin") {
		t.Fatal("Vary: Origin missing (a cache could serve this response to a CORS request)")
	}
}

func TestCORSPreflight(t *testing.T) {
	req := corsReq("OPTIONS", "https://app.example.com")
	req.Header.Set("Access-Control-Request-Method", "DELETE")
	req.Header.Set("Access-Control-Request-Headers", "authorization")

	var called bool
	rec := serve(CORS(corsCfg)(ok(&called)), req)
	if called {
		t.Fatal("preflight reached the handler")
	}
	if rec.Code != http.StatusNoContent {
		t.Fatalf("status = %d, want 204", rec.Code)
	}
	for k, want := range map[string]string{
		"Access-Control-Allow-Origin":  "https://app.example.com",
		"Access-Control-Allow-Methods": "GET, POST, DELETE",
		"Access-Control-Allow-Headers": "Content-Type, Authorization",
		"Access-Control-Max-Age":       "600",
	} {
		if got := rec.Header().Get(k); got != want {
			t.Errorf("%s = %q, want %q", k, got, want)
		}
	}
	if !hasVary(rec.Header(), "Origin") {
		t.Error("Vary: Origin missing")
	}
}

func TestCORSPreflightDisallowedOrigin(t *testing.T) {
	req := corsReq("OPTIONS", "https://evil.example.com")
	req.Header.Set("Access-Control-Request-Method", "DELETE")

	var called bool
	rec := serve(CORS(corsCfg)(ok(&called)), req)
	if called {
		t.Fatal("preflight reached the handler")
	}
	if rec.Code != http.StatusNoContent {
		t.Fatalf("status = %d, want 204", rec.Code)
	}
	for _, k := range []string{"Access-Control-Allow-Origin", "Access-Control-Allow-Methods", "Access-Control-Allow-Headers"} {
		if got := rec.Header().Get(k); got != "" {
			t.Errorf("%s = %q, want none for a disallowed origin", k, got)
		}
	}
}

func TestCORSPlainOptionsIsNotPreflight(t *testing.T) {
	// OPTIONS without Access-Control-Request-Method is an ordinary request.
	var called bool
	serve(CORS(corsCfg)(ok(&called)), corsReq("OPTIONS", "https://app.example.com"))
	if !called {
		t.Fatal("plain OPTIONS request did not reach the handler")
	}
}

func TestCORSCredentials(t *testing.T) {
	cfg := corsCfg
	cfg.AllowCredentials = true

	var called bool
	rec := serve(CORS(cfg)(ok(&called)), corsReq("GET", "https://app.example.com"))
	if got := rec.Header().Get("Access-Control-Allow-Credentials"); got != "true" {
		t.Fatalf("Access-Control-Allow-Credentials = %q, want true", got)
	}

	rec = serve(CORS(cfg)(ok(&called)), corsReq("GET", "https://evil.example.com"))
	if got := rec.Header().Get("Access-Control-Allow-Credentials"); got != "" {
		t.Fatalf("disallowed origin got Access-Control-Allow-Credentials = %q, want none", got)
	}
}

func TestCORSWildcard(t *testing.T) {
	cfg := CORSConfig{AllowedOrigins: []string{"*"}}
	var called bool
	rec := serve(CORS(cfg)(ok(&called)), corsReq("GET", "https://anyone.example"))
	if got := rec.Header().Get("Access-Control-Allow-Origin"); got != "*" {
		t.Fatalf("wildcard without credentials: Access-Control-Allow-Origin = %q, want *", got)
	}

	// With credentials, "*" is invalid for browsers and reflecting any origin
	// would let every site read authenticated responses. It must match nothing.
	cfg.AllowCredentials = true
	rec = serve(CORS(cfg)(ok(&called)), corsReq("GET", "https://anyone.example"))
	if got := rec.Header().Get("Access-Control-Allow-Origin"); got != "" {
		t.Fatalf("wildcard with credentials: Access-Control-Allow-Origin = %q, want none", got)
	}
	if got := rec.Header().Get("Access-Control-Allow-Credentials"); got != "" {
		t.Fatalf("wildcard with credentials: Access-Control-Allow-Credentials = %q, want none", got)
	}
}

func TestCORSKeepsExistingVary(t *testing.T) {
	h := CORS(corsCfg)(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Add("Vary", "Accept-Encoding")
	}))
	rec := serve(h, corsReq("GET", "https://app.example.com"))
	vary := rec.Header().Values("Vary")
	if !hasVary(rec.Header(), "Origin") || !slices.Contains(vary, "Accept-Encoding") {
		t.Fatalf("Vary = %q, want both Origin and Accept-Encoding", vary)
	}
}

func TestRedirectHTTPS(t *testing.T) {
	var called bool
	h := RedirectHTTPS("", false)(ok(&called))

	rec := serve(h, httptest.NewRequest("POST", "http://api.example.com/orders?id=7", nil))
	if called {
		t.Fatal("plain HTTP request reached the handler")
	}
	if rec.Code != http.StatusPermanentRedirect {
		t.Fatalf("status = %d, want 308", rec.Code)
	}
	if got, want := rec.Header().Get("Location"), "https://api.example.com/orders?id=7"; got != want {
		t.Fatalf("Location = %q, want %q", got, want)
	}

	req := httptest.NewRequest("GET", "/", nil)
	req.TLS = &tls.ConnectionState{}
	serve(h, req)
	if !called {
		t.Fatal("HTTPS request did not reach the handler")
	}
}

func TestRedirectHTTPSCanonicalHostAndProxy(t *testing.T) {
	var called bool
	h := RedirectHTTPS("api.example.com", true)(ok(&called))

	rec := serve(h, httptest.NewRequest("GET", "http://evil.example/login", nil))
	if got, want := rec.Header().Get("Location"), "https://api.example.com/login"; got != want {
		t.Fatalf("Location = %q, want %q (never redirect to a client-chosen host)", got, want)
	}

	req := httptest.NewRequest("GET", "/", nil)
	req.Header.Set("X-Forwarded-Proto", "https")
	serve(h, req)
	if !called {
		t.Fatal("request marked https by a trusted proxy did not reach the handler")
	}
}
