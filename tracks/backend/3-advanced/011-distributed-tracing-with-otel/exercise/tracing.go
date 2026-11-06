// Package exercise: W3C Trace Context propagation, the core of distributed tracing,
// with the standard library only.
package exercise

import (
	"context"
	"crypto/rand"
	"errors"
	"net/http"
)

type TraceID [16]byte
type SpanID [8]byte

// SpanContext is the part of a span that crosses process boundaries.
type SpanContext struct {
	TraceID TraceID
	SpanID  SpanID
	Sampled bool
}

// IsValid reports whether both IDs are non-zero. (Given.)
func (sc SpanContext) IsValid() bool {
	return sc.TraceID != (TraceID{}) && sc.SpanID != (SpanID{})
}

var ErrInvalidTraceparent = errors.New("invalid traceparent")

// ParseTraceparent parses a W3C traceparent header (version 00 only):
//
//	00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01
//	version(2)-trace-id(32)-parent-id(16)-flags(2), all lowercase hex
//
// Rules: exactly 55 chars, '-' separators, lowercase hex only, version "00",
// trace-id and parent-id not all zeros. Sampled is bit 0 of flags (other bits ignored).
// Any violation returns ErrInvalidTraceparent.
//
// Hint: separators are at s[2], s[35], s[52]. hex.Decode(sc.TraceID[:], []byte(...))
// fills the array, but it also accepts A-F, so check for lowercase hex yourself first.
func ParseTraceparent(s string) (SpanContext, error) {
	// TODO
	return SpanContext{}, nil
}

// Traceparent formats sc as a version-00 traceparent header value.
// Hint: hex.EncodeToString(sc.TraceID[:]); flags "01" if sampled, else "00".
func (sc SpanContext) Traceparent() string {
	// TODO
	return ""
}

// IDGenerator creates IDs. Injected so tests are deterministic.
type IDGenerator interface {
	NewTraceID() TraceID
	NewSpanID() SpanID
}

// RandomIDs is the production IDGenerator. (Given.)
type RandomIDs struct{}

func (RandomIDs) NewTraceID() (id TraceID) { _, _ = rand.Read(id[:]); return id }
func (RandomIDs) NewSpanID() (id SpanID)   { _, _ = rand.Read(id[:]); return id }

type spanKey struct{}

// ContextWithSpan returns a copy of ctx carrying sc as the current span.
func ContextWithSpan(ctx context.Context, sc SpanContext) context.Context {
	// TODO
	return ctx
}

// SpanFromContext returns the current span, if any.
func SpanFromContext(ctx context.Context) (SpanContext, bool) {
	// TODO
	return SpanContext{}, false
}

// StartChild starts a new span. If ctx has a current span, the new span is its
// child: same trace ID and sampling decision, new span ID. Otherwise it starts
// a new trace (new trace ID and span ID, Sampled = true). It returns a context
// carrying the new span.
func StartChild(ctx context.Context, ids IDGenerator) (context.Context, SpanContext) {
	// TODO
	return ctx, SpanContext{}
}

// Middleware extracts an incoming traceparent header (if valid) as the remote
// parent, starts a server span with StartChild, and passes the span on in the
// request context. An invalid header is ignored: start a new trace, never fail
// the request because of tracing.
func Middleware(ids IDGenerator, next http.Handler) http.Handler {
	// TODO
	return next
}

// Inject writes the current span from ctx into the outgoing request headers,
// so the next service continues the same trace. No span: no header.
func Inject(ctx context.Context, h http.Header) {
	// TODO
}
