// Package exercise: security headers, HSTS, CORS and HTTPS redirects as middleware.
package exercise

import (
	"net/http"
	"time"
)

// Middleware wraps a handler with extra behaviour.
type Middleware func(http.Handler) http.Handler

// Defaults used when a HeadersConfig field is left empty.
const (
	DefaultCSP            = "default-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
	DefaultReferrerPolicy = "strict-origin-when-cross-origin"
	DefaultHSTSMaxAge     = 365 * 24 * time.Hour
)

// HeadersConfig configures SecurityHeaders.
type HeadersConfig struct {
	CSP                   string        // Content-Security-Policy; "" means DefaultCSP
	ReferrerPolicy        string        // Referrer-Policy; "" means DefaultReferrerPolicy
	HSTSMaxAge            time.Duration // Strict-Transport-Security max-age; 0 means DefaultHSTSMaxAge
	HSTSIncludeSubdomains bool          // add "; includeSubDomains"
	HSTSPreload           bool          // add "; preload" (only if you really submit to the preload list)
	TrustProxy            bool          // believe X-Forwarded-Proto (only behind your own load balancer)
}

// IsHTTPS reports whether the client reached us over HTTPS: either the
// connection itself is TLS, or trustProxy is true and the load balancer that
// terminated TLS says so in X-Forwarded-Proto.
// Hint: r.TLS != nil means the connection is TLS. Compare the header with
// strings.EqualFold(..., "https").
func IsHTTPS(r *http.Request, trustProxy bool) bool {
	// TODO
	return false
}

// SecurityHeaders sets Content-Security-Policy, X-Content-Type-Options: nosniff,
// Referrer-Policy and Cross-Origin-Opener-Policy: same-origin on every response,
// and Strict-Transport-Security only on responses to HTTPS requests.
//
// The HSTS value is "max-age=<seconds>", plus "; includeSubDomains" and/or
// "; preload" when configured. Example: "max-age=7200; includeSubDomains".
// Hint: build the header strings once, outside the per-request func. Set headers
// with w.Header().Set(...) *before* calling next (after the handler writes, it's
// too late).
func SecurityHeaders(cfg HeadersConfig) Middleware {
	// TODO
	return func(next http.Handler) http.Handler { return next }
}

// CORSConfig configures CORS.
type CORSConfig struct {
	AllowedOrigins   []string      // exact origins, e.g. "https://app.example.com"; "*" allowed only without credentials
	AllowedMethods   []string      // returned on preflight, e.g. GET, POST
	AllowedHeaders   []string      // returned on preflight, e.g. Content-Type, Authorization
	AllowCredentials bool          // send Access-Control-Allow-Credentials: true
	MaxAge           time.Duration // how long the browser may cache a preflight; 0 means don't send
}

// CORS lets browsers on the allowlisted origins call this API.
//
//   - Every response gets Vary: Origin (the answer depends on the Origin header).
//     Use w.Header().Add, not Set, so you keep Vary values set by others.
//   - Access-Control-Allow-Origin echoes the Origin only on an exact allowlist match.
//     "*" in the allowlist means any origin, but only when AllowCredentials is false.
//   - Access-Control-Allow-Credentials: true only for allowed origins, and only
//     when AllowCredentials is set.
//   - A preflight (OPTIONS with Access-Control-Request-Method) is answered with 204
//     and never reaches next, whether or not the origin is allowed. For allowed
//     origins it carries Allow-Methods and Allow-Headers (joined with ", ") and
//     Max-Age in whole seconds.
//   - Other requests always reach next: CORS decides what the browser lets the
//     page read, it does not block the request on the server.
//
// Hint: slices.Contains does exact matching. Never use strings.HasPrefix,
// HasSuffix or Contains on origins.
func CORS(cfg CORSConfig) Middleware {
	// TODO
	return func(next http.Handler) http.Handler { return next }
}

// RedirectHTTPS sends plain-HTTP requests to the same host and path over HTTPS
// with 308 Permanent Redirect (which, unlike 301, keeps the method and body).
// HTTPS requests pass through. canonicalHost, if not empty, is used instead of
// the client-controlled Host header.
// Hint: http.Redirect(w, r, "https://"+host+r.URL.RequestURI(), http.StatusPermanentRedirect).
func RedirectHTTPS(canonicalHost string, trustProxy bool) Middleware {
	// TODO
	return func(next http.Handler) http.Handler { return next }
}
