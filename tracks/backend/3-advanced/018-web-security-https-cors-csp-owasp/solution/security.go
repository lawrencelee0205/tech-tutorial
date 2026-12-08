// Package solution: security headers, HSTS, CORS and HTTPS redirects as middleware.
package solution

import (
	"net/http"
	"slices"
	"strconv"
	"strings"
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
func IsHTTPS(r *http.Request, trustProxy bool) bool {
	if r.TLS != nil {
		return true
	}
	return trustProxy && strings.EqualFold(r.Header.Get("X-Forwarded-Proto"), "https")
}

// SecurityHeaders sets Content-Security-Policy, X-Content-Type-Options: nosniff,
// Referrer-Policy and Cross-Origin-Opener-Policy: same-origin on every response,
// and Strict-Transport-Security only on responses to HTTPS requests.
func SecurityHeaders(cfg HeadersConfig) Middleware {
	csp := orDefault(cfg.CSP, DefaultCSP)
	referrer := orDefault(cfg.ReferrerPolicy, DefaultReferrerPolicy)
	maxAge := cfg.HSTSMaxAge
	if maxAge <= 0 {
		maxAge = DefaultHSTSMaxAge
	}
	hsts := "max-age=" + strconv.FormatInt(int64(maxAge/time.Second), 10)
	if cfg.HSTSIncludeSubdomains {
		hsts += "; includeSubDomains"
	}
	if cfg.HSTSPreload {
		hsts += "; preload"
	}

	return func(next http.Handler) http.Handler {
		return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			h := w.Header()
			h.Set("Content-Security-Policy", csp)
			h.Set("X-Content-Type-Options", "nosniff")
			h.Set("Referrer-Policy", referrer)
			h.Set("Cross-Origin-Opener-Policy", "same-origin")
			if IsHTTPS(r, cfg.TrustProxy) {
				h.Set("Strict-Transport-Security", hsts)
			}
			next.ServeHTTP(w, r)
		})
	}
}

func orDefault(v, def string) string {
	if v == "" {
		return def
	}
	return v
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
//   - Access-Control-Allow-Origin echoes the Origin only on an exact allowlist match.
//     "*" in the allowlist means any origin, but only when AllowCredentials is false.
//   - A preflight (OPTIONS with Access-Control-Request-Method) is answered with 204
//     and never reaches next, whether or not the origin is allowed.
//   - Other requests always reach next: CORS decides what the browser lets the
//     page read, it does not block the request on the server.
func CORS(cfg CORSConfig) Middleware {
	methods := strings.Join(cfg.AllowedMethods, ", ")
	headers := strings.Join(cfg.AllowedHeaders, ", ")
	wildcard := !cfg.AllowCredentials && slices.Contains(cfg.AllowedOrigins, "*")

	return func(next http.Handler) http.Handler {
		return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			h := w.Header()
			h.Add("Vary", "Origin")
			origin := r.Header.Get("Origin")
			preflight := r.Method == http.MethodOptions && r.Header.Get("Access-Control-Request-Method") != ""

			allowed := false
			if origin != "" {
				switch {
				case origin != "*" && slices.Contains(cfg.AllowedOrigins, origin):
					allowed = true
					h.Set("Access-Control-Allow-Origin", origin)
				case wildcard:
					allowed = true
					h.Set("Access-Control-Allow-Origin", "*")
				}
			}
			if allowed && cfg.AllowCredentials {
				h.Set("Access-Control-Allow-Credentials", "true")
			}

			if !preflight {
				next.ServeHTTP(w, r)
				return
			}

			h.Add("Vary", "Access-Control-Request-Method")
			h.Add("Vary", "Access-Control-Request-Headers")
			if allowed {
				if methods != "" {
					h.Set("Access-Control-Allow-Methods", methods)
				}
				if headers != "" {
					h.Set("Access-Control-Allow-Headers", headers)
				}
				if cfg.MaxAge > 0 {
					h.Set("Access-Control-Max-Age", strconv.FormatInt(int64(cfg.MaxAge/time.Second), 10))
				}
			}
			w.WriteHeader(http.StatusNoContent)
		})
	}
}

// RedirectHTTPS sends plain-HTTP requests to the same host and path over HTTPS
// with 308 Permanent Redirect (which, unlike 301, keeps the method and body).
// HTTPS requests pass through. canonicalHost, if not empty, is used instead of
// the client-controlled Host header.
func RedirectHTTPS(canonicalHost string, trustProxy bool) Middleware {
	return func(next http.Handler) http.Handler {
		return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			if IsHTTPS(r, trustProxy) {
				next.ServeHTTP(w, r)
				return
			}
			host := orDefault(canonicalHost, r.Host)
			http.Redirect(w, r, "https://"+host+r.URL.RequestURI(), http.StatusPermanentRedirect)
		})
	}
}
