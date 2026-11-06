// Package solution: W3C Trace Context propagation, the core of distributed tracing,
// with the standard library only.
package solution

import (
	"context"
	"crypto/rand"
	"encoding/hex"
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
func ParseTraceparent(s string) (SpanContext, error) {
	if len(s) != 55 || s[2] != '-' || s[35] != '-' || s[52] != '-' {
		return SpanContext{}, ErrInvalidTraceparent
	}
	version, traceID, spanID, flags := s[0:2], s[3:35], s[36:52], s[53:55]
	if version != "00" || !isLowerHex(traceID) || !isLowerHex(spanID) || !isLowerHex(flags) {
		return SpanContext{}, ErrInvalidTraceparent
	}
	var sc SpanContext
	var f [1]byte
	// Already validated as hex of the right length, so these cannot fail.
	_, _ = hex.Decode(sc.TraceID[:], []byte(traceID))
	_, _ = hex.Decode(sc.SpanID[:], []byte(spanID))
	_, _ = hex.Decode(f[:], []byte(flags))
	if !sc.IsValid() {
		return SpanContext{}, ErrInvalidTraceparent
	}
	sc.Sampled = f[0]&1 == 1
	return sc, nil
}

// isLowerHex reports whether s is only 0-9 and a-f. (hex.Decode alone would accept A-F.)
func isLowerHex(s string) bool {
	for i := 0; i < len(s); i++ {
		c := s[i]
		if !(c >= '0' && c <= '9') && !(c >= 'a' && c <= 'f') {
			return false
		}
	}
	return true
}

// Traceparent formats sc as a version-00 traceparent header value.
func (sc SpanContext) Traceparent() string {
	flags := "00"
	if sc.Sampled {
		flags = "01"
	}
	return "00-" + hex.EncodeToString(sc.TraceID[:]) + "-" + hex.EncodeToString(sc.SpanID[:]) + "-" + flags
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
	return context.WithValue(ctx, spanKey{}, sc)
}

// SpanFromContext returns the current span, if any.
func SpanFromContext(ctx context.Context) (SpanContext, bool) {
	sc, ok := ctx.Value(spanKey{}).(SpanContext)
	return sc, ok
}

// StartChild starts a new span. If ctx has a current span, the new span is its
// child: same trace ID and sampling decision, new span ID. Otherwise it starts
// a new trace (new trace ID and span ID, Sampled = true). It returns a context
// carrying the new span.
func StartChild(ctx context.Context, ids IDGenerator) (context.Context, SpanContext) {
	sc := SpanContext{SpanID: ids.NewSpanID()}
	if parent, ok := SpanFromContext(ctx); ok {
		sc.TraceID = parent.TraceID
		sc.Sampled = parent.Sampled // respect the upstream sampling decision
	} else {
		sc.TraceID = ids.NewTraceID()
		sc.Sampled = true
	}
	return ContextWithSpan(ctx, sc), sc
}

// Middleware extracts an incoming traceparent header (if valid) as the remote
// parent, starts a server span with StartChild, and passes the span on in the
// request context. An invalid header is ignored: start a new trace, never fail
// the request because of tracing.
func Middleware(ids IDGenerator, next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		ctx := r.Context()
		if parent, err := ParseTraceparent(r.Header.Get("traceparent")); err == nil {
			ctx = ContextWithSpan(ctx, parent)
		}
		ctx, _ = StartChild(ctx, ids)
		next.ServeHTTP(w, r.WithContext(ctx))
	})
}

// Inject writes the current span from ctx into the outgoing request headers,
// so the next service continues the same trace. No span: no header.
func Inject(ctx context.Context, h http.Header) {
	if sc, ok := SpanFromContext(ctx); ok {
		h.Set("traceparent", sc.Traceparent())
	}
}
