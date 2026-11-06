// Package solution: errors that carry meaning, and logs that carry context.
package solution

import (
	"context"
	"encoding/json"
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
func HTTPStatus(err error) int {
	var ve *ValidationError
	switch {
	case err == nil:
		return http.StatusOK
	case errors.As(err, &ve):
		return http.StatusBadRequest
	case errors.Is(err, ErrNotFound):
		return http.StatusNotFound
	case errors.Is(err, context.DeadlineExceeded):
		return http.StatusGatewayTimeout
	default:
		return http.StatusInternalServerError
	}
}

// PublicMessage is what clients may see. Internal details stay in the logs:
// nil -> "", *ValidationError -> its Error(), ErrNotFound -> "not found",
// context.DeadlineExceeded -> "upstream timeout", anything else -> "internal error".
func PublicMessage(err error) string {
	var ve *ValidationError
	switch {
	case err == nil:
		return ""
	case errors.As(err, &ve):
		return ve.Error()
	case errors.Is(err, ErrNotFound):
		return "not found"
	case errors.Is(err, context.DeadlineExceeded):
		return "upstream timeout"
	default:
		return "internal error"
	}
}

// ctxKey is unexported so no other package can collide with our context key.
type ctxKey struct{}

// WithRequestID returns a copy of ctx carrying the request ID.
func WithRequestID(ctx context.Context, id string) context.Context {
	return context.WithValue(ctx, ctxKey{}, id)
}

// RequestID returns the request ID in ctx, or "" if there is none.
func RequestID(ctx context.Context) string {
	id, _ := ctx.Value(ctxKey{}).(string)
	return id
}

// LoggerFrom returns base with a "request_id" attribute when ctx has one,
// so every line logged for this request can be found with one query.
func LoggerFrom(ctx context.Context, base *slog.Logger) *slog.Logger {
	if id := RequestID(ctx); id != "" {
		return base.With(slog.String("request_id", id))
	}
	return base
}

// WriteError logs err and writes a safe JSON error response.
//   - Log message "request failed" with attributes request_id (via LoggerFrom),
//     status (int) and error (the full err.Error(), for us).
//   - Level: Warn for 4xx (the client's problem), Error for 5xx (ours; may page someone).
//   - Response: the status code and {"error": PublicMessage(err)}.
func WriteError(ctx context.Context, logger *slog.Logger, w http.ResponseWriter, err error) {
	status := HTTPStatus(err)
	level := slog.LevelWarn
	if status >= 500 {
		level = slog.LevelError
	}
	LoggerFrom(ctx, logger).LogAttrs(ctx, level, "request failed",
		slog.Int("status", status),
		slog.String("error", err.Error()),
	)
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(map[string]string{"error": PublicMessage(err)})
}
