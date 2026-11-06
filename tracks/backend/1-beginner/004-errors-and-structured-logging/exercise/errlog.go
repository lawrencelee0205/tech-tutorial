// Package exercise: errors that carry meaning, and logs that carry context.
package exercise

import (
	"context"
	"errors"
	"log/slog"
	"net/http"
)

// ErrNotFound is a sentinel error: compare with errors.Is.
var ErrNotFound = errors.New("not found")

// ValidationError is a custom error type: it carries data (which field, why)
// that callers extract with errors.As.
type ValidationError struct {
	Field  string
	Reason string
}

func (e *ValidationError) Error() string { return e.Field + ": " + e.Reason }

// HTTPStatus maps an error, however deeply wrapped, to a status code:
// nil -> 200, *ValidationError -> 400, ErrNotFound -> 404,
// context.DeadlineExceeded -> 504, anything else -> 500.
// Hint: var ve *ValidationError; errors.As(err, &ve). errors.Is for sentinels.
func HTTPStatus(err error) int {
	// TODO
	return 0
}

// PublicMessage is what clients may see. Internal details stay in the logs:
// nil -> "", *ValidationError -> its Error(), ErrNotFound -> "not found",
// context.DeadlineExceeded -> "upstream timeout", anything else -> "internal error".
func PublicMessage(err error) string {
	// TODO
	return ""
}

// ctxKey is unexported so no other package can collide with our context key.
type ctxKey struct{}

// WithRequestID returns a copy of ctx carrying the request ID.
// Hint: context.WithValue(ctx, ctxKey{}, id)
func WithRequestID(ctx context.Context, id string) context.Context {
	// TODO
	return ctx
}

// RequestID returns the request ID in ctx, or "" if there is none.
// Hint: a comma-ok type assertion on ctx.Value(ctxKey{}).
func RequestID(ctx context.Context) string {
	// TODO
	return ""
}

// LoggerFrom returns base with a "request_id" attribute when ctx has one,
// so every line logged for this request can be found with one query.
// Hint: base.With(slog.String("request_id", id))
func LoggerFrom(ctx context.Context, base *slog.Logger) *slog.Logger {
	// TODO
	return base
}

// WriteError logs err and writes a safe JSON error response.
//   - Log message "request failed" with attributes request_id (via LoggerFrom),
//     status (int) and error (the full err.Error(), for us).
//   - Level: Warn for 4xx (the client's problem), Error for 5xx (ours; may page someone).
//   - Response: the status code and {"error": PublicMessage(err)}.
//
// Hint: logger.LogAttrs(ctx, level, "request failed", slog.Int(...), slog.String(...)),
// then Content-Type header, WriteHeader, json.NewEncoder(w).Encode(...).
func WriteError(ctx context.Context, logger *slog.Logger, w http.ResponseWriter, err error) {
	// TODO
}
