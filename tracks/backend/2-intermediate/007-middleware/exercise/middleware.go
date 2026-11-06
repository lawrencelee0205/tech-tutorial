// Package exercise: cross-cutting HTTP concerns as composable middleware.
package exercise

import (
	"context"
	"log/slog"
	"net/http"
	"time"
)

// Middleware wraps a handler with extra behaviour.
type Middleware func(http.Handler) http.Handler

// Chain wraps h so that mws[0] is the outermost layer: a request passes through
// mws[0], then mws[1], ..., then h.
// Hint: loop over mws backwards, h = mws[i](h).
func Chain(h http.Handler, mws ...Middleware) http.Handler {
	// TODO
	return h
}

type requestIDKey struct{}

// RequestIDFrom returns the request ID stored by the RequestID middleware, or "".
func RequestIDFrom(ctx context.Context) string {
	// TODO
	return ""
}

// RequestID reuses the incoming X-Request-ID header if present (and at most 128
// bytes), otherwise generates one with newID. It stores the ID in the request
// context and echoes it in the X-Request-ID response header.
//
// Shape of every middleware:
//
//	return func(next http.Handler) http.Handler {
//		return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
//			// before
//			next.ServeHTTP(w, r.WithContext(ctx))
//			// after
//		})
//	}
func RequestID(newID func() string) Middleware {
	// TODO
	return func(next http.Handler) http.Handler { return next }
}

// TODO: a statusRecorder type that embeds http.ResponseWriter and overrides
// WriteHeader(code int) to remember the code. Logging needs it.

// Logging logs one Info line per request with message "request" and attributes
// method, path, status, duration and request_id.
// Hint: wrap w in your statusRecorder (default status 200), call next, then
// logger.LogAttrs(..., slog.String, slog.Int, slog.Duration(...time.Since(start))).
func Logging(logger *slog.Logger) Middleware {
	// TODO
	return func(next http.Handler) http.Handler { return next }
}

// Recover turns a panic in a handler into a 500 response and an Error log line
// (message "panic recovered", attributes panic, request_id and stack), so one bad
// request can't take down the process or leave the client hanging.
// Hint: defer func() { if v := recover(); v != nil { ... } }() before next.ServeHTTP.
// Re-panic if v == http.ErrAbortHandler. fmt.Sprint(v) and runtime/debug.Stack() help.
func Recover(logger *slog.Logger) Middleware {
	// TODO
	return func(next http.Handler) http.Handler { return next }
}

// Timeout gives every request a context deadline d from now. Handlers and the
// calls they make (DB, HTTP) must pass r.Context() on for this to have any effect.
// Hint: context.WithTimeout(r.Context(), d); defer cancel(); r.WithContext(ctx).
func Timeout(d time.Duration) Middleware {
	// TODO
	return func(next http.Handler) http.Handler { return next }
}
