package exercise

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

// The example from the W3C Trace Context spec.
const example = "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"

// seqIDs is a deterministic IDGenerator: each call returns the next number.
type seqIDs struct{ n byte }

func (s *seqIDs) NewTraceID() TraceID { s.n++; var id TraceID; id[15] = s.n; return id }
func (s *seqIDs) NewSpanID() SpanID   { s.n++; var id SpanID; id[7] = s.n; return id }

func TestParseTraceparentValid(t *testing.T) {
	sc, err := ParseTraceparent(example)
	if err != nil {
		t.Fatalf("ParseTraceparent(example) error: %v", err)
	}
	if sc.TraceID[0] != 0x4b || sc.TraceID[15] != 0x36 || sc.SpanID[0] != 0x00 || sc.SpanID[7] != 0xb7 || !sc.Sampled {
		t.Fatalf("parsed %+v", sc)
	}

	sc, err = ParseTraceparent(strings.TrimSuffix(example, "01") + "00")
	if err != nil || sc.Sampled {
		t.Fatalf("flags 00: sampled = %v, err %v; want false, nil", sc.Sampled, err)
	}
	sc, err = ParseTraceparent(strings.TrimSuffix(example, "01") + "03")
	if err != nil || !sc.Sampled {
		t.Fatalf("flags 03: sampled = %v, err %v; want true (only bit 0 matters)", sc.Sampled, err)
	}
}

func TestParseTraceparentInvalid(t *testing.T) {
	tests := map[string]string{
		"empty":           "",
		"too long":        example + "0",
		"uppercase hex":   strings.ToUpper(example),
		"zero trace id":   "00-00000000000000000000000000000000-00f067aa0ba902b7-01",
		"zero parent id":  "00-4bf92f3577b34da6a3ce929d0e0e4736-0000000000000000-01",
		"version ff":      "ff" + example[2:],
		"wrong separator": "00_4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01",
		"non-hex flags":   strings.TrimSuffix(example, "01") + "0g",
		"non-hex trace":   "00-4bf92f3577b34da6a3ce929d0e0e47zz-00f067aa0ba902b7-01",
	}
	for name, in := range tests {
		t.Run(name, func(t *testing.T) {
			if _, err := ParseTraceparent(in); !errors.Is(err, ErrInvalidTraceparent) {
				t.Fatalf("ParseTraceparent(%q) error = %v, want ErrInvalidTraceparent", in, err)
			}
		})
	}
}

func TestTraceparentRoundTrip(t *testing.T) {
	sc, err := ParseTraceparent(example)
	if err != nil {
		t.Fatal(err)
	}
	if got := sc.Traceparent(); got != example {
		t.Fatalf("Traceparent() = %q, want %q", got, example)
	}
}

func TestStartChild(t *testing.T) {
	ids := &seqIDs{}

	ctx, root := StartChild(context.Background(), ids)
	if !root.IsValid() || !root.Sampled {
		t.Fatalf("root span = %+v, want a valid, sampled new trace", root)
	}
	if cur, ok := SpanFromContext(ctx); !ok || cur != root {
		t.Fatalf("SpanFromContext = %+v, %v; want the root span", cur, ok)
	}

	_, child := StartChild(ctx, ids)
	if child.TraceID != root.TraceID || child.SpanID == root.SpanID || !nonZero(child.SpanID) {
		t.Fatalf("child = %+v, want same trace as %+v with a new span id", child, root)
	}
}

func nonZero(id SpanID) bool { return id != (SpanID{}) }

// serve runs h for one request with the given traceparent header ("" = none)
// and returns the span the handler saw.
func serve(t *testing.T, h func(http.Handler) http.Handler, traceparent string) SpanContext {
	t.Helper()
	var seen SpanContext
	var ok bool
	handler := h(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		seen, ok = SpanFromContext(r.Context())
	}))
	req := httptest.NewRequest("GET", "/", nil)
	if traceparent != "" {
		req.Header.Set("traceparent", traceparent)
	}
	handler.ServeHTTP(httptest.NewRecorder(), req)
	if !ok {
		t.Fatal("handler found no span in the request context")
	}
	return seen
}

func TestMiddlewareContinuesIncomingTrace(t *testing.T) {
	ids := &seqIDs{}
	mw := func(next http.Handler) http.Handler { return Middleware(ids, next) }
	incoming, _ := ParseTraceparent(strings.TrimSuffix(example, "01") + "00") // upstream chose: not sampled

	sc := serve(t, mw, incoming.Traceparent())
	if sc.TraceID != incoming.TraceID {
		t.Fatalf("trace id = %x, want the incoming %x", sc.TraceID, incoming.TraceID)
	}
	if sc.SpanID == incoming.SpanID || !nonZero(sc.SpanID) {
		t.Fatalf("span id = %x, want a new span id (the incoming one is our parent)", sc.SpanID)
	}
	if sc.Sampled {
		t.Fatal("sampled = true, want the upstream decision (false) to be respected")
	}
}

func TestMiddlewareStartsNewTrace(t *testing.T) {
	for _, header := range []string{"", "garbage", strings.ToUpper(example)} {
		ids := &seqIDs{}
		mw := func(next http.Handler) http.Handler { return Middleware(ids, next) }
		if sc := serve(t, mw, header); !sc.IsValid() || !sc.Sampled {
			t.Fatalf("header %q: span = %+v, want a valid new sampled trace", header, sc)
		}
	}
}

func TestInject(t *testing.T) {
	h := http.Header{}
	Inject(context.Background(), h)
	if v := h.Get("traceparent"); v != "" {
		t.Fatalf("no span: traceparent = %q, want none", v)
	}
	sc, _ := ParseTraceparent(example)
	Inject(ContextWithSpan(context.Background(), sc), h)
	if v := h.Get("traceparent"); v != example {
		t.Fatalf("traceparent = %q, want %q", v, example)
	}
}

// Service A receives a request, calls service B, and both spans share one trace.
func TestPropagationAcrossServices(t *testing.T) {
	ids := &seqIDs{}
	var spanA, spanB SpanContext

	serviceB := Middleware(ids, http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		spanB, _ = SpanFromContext(r.Context())
	}))
	serviceA := Middleware(ids, http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		spanA, _ = SpanFromContext(r.Context())
		// The outgoing call. Its context is fresh, as in a real second process:
		// only the header can carry the trace across.
		out := httptest.NewRequest("GET", "/b", nil)
		Inject(r.Context(), out.Header)
		serviceB.ServeHTTP(httptest.NewRecorder(), out)
	}))

	serviceA.ServeHTTP(httptest.NewRecorder(), httptest.NewRequest("GET", "/a", nil))

	if !spanA.IsValid() || !spanB.IsValid() {
		t.Fatalf("spans: A %+v, B %+v; want both valid", spanA, spanB)
	}
	if spanA.TraceID != spanB.TraceID {
		t.Fatalf("A and B are in different traces (%x vs %x): propagation is broken", spanA.TraceID, spanB.TraceID)
	}
	if spanA.SpanID == spanB.SpanID {
		t.Fatal("A and B have the same span id, want one span per service")
	}
}
