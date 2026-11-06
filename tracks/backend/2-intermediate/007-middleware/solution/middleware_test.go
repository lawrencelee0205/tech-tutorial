package solution

import (
	"bytes"
	"encoding/json"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"reflect"
	"strings"
	"testing"
	"time"
)

func newLogger(buf *bytes.Buffer) *slog.Logger {
	return slog.New(slog.NewJSONHandler(buf, nil))
}

// logLines parses every JSON log line in buf.
func logLines(t *testing.T, buf *bytes.Buffer) []map[string]any {
	t.Helper()
	var out []map[string]any
	for _, line := range strings.Split(strings.TrimSpace(buf.String()), "\n") {
		if line == "" {
			continue
		}
		var m map[string]any
		if err := json.Unmarshal([]byte(line), &m); err != nil {
			t.Fatalf("bad log line %q: %v", line, err)
		}
		out = append(out, m)
	}
	return out
}

func findLog(lines []map[string]any, msg string) map[string]any {
	for _, l := range lines {
		if l["msg"] == msg {
			return l
		}
	}
	return nil
}

func get(h http.Handler) *httptest.ResponseRecorder {
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, httptest.NewRequest("GET", "/orders", nil))
	return rec
}

func TestChainOrder(t *testing.T) {
	var order []string
	mw := func(name string) Middleware {
		return func(next http.Handler) http.Handler {
			return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				order = append(order, name)
				next.ServeHTTP(w, r)
			})
		}
	}
	h := Chain(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		order = append(order, "handler")
	}), mw("a"), mw("b"))
	get(h)
	if want := []string{"a", "b", "handler"}; !reflect.DeepEqual(order, want) {
		t.Fatalf("order = %v, want %v (first middleware is outermost)", order, want)
	}
}

func TestRequestID(t *testing.T) {
	var seen string
	h := RequestID(func() string { return "gen-1" })(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		seen = RequestIDFrom(r.Context())
	}))

	rec := get(h)
	if seen != "gen-1" || rec.Header().Get("X-Request-ID") != "gen-1" {
		t.Fatalf("generated id: context %q, header %q; want gen-1", seen, rec.Header().Get("X-Request-ID"))
	}

	req := httptest.NewRequest("GET", "/", nil)
	req.Header.Set("X-Request-ID", "from-edge")
	rec = httptest.NewRecorder()
	h.ServeHTTP(rec, req)
	if seen != "from-edge" || rec.Header().Get("X-Request-ID") != "from-edge" {
		t.Fatalf("incoming id: context %q, header %q; want from-edge", seen, rec.Header().Get("X-Request-ID"))
	}
}

func TestRecover(t *testing.T) {
	var buf bytes.Buffer
	h := Recover(newLogger(&buf))(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		panic("boom")
	}))

	var rec *httptest.ResponseRecorder
	func() {
		defer func() {
			if v := recover(); v != nil {
				t.Fatalf("panic escaped the middleware: %v", v)
			}
		}()
		rec = get(h)
	}()

	if rec.Code != http.StatusInternalServerError {
		t.Fatalf("status = %d, want 500", rec.Code)
	}
	entry := findLog(logLines(t, &buf), "panic recovered")
	if entry == nil || entry["level"] != "ERROR" || entry["panic"] != "boom" {
		t.Fatalf("want an ERROR \"panic recovered\" log with panic=boom, got %q", buf.String())
	}
}

func TestLoggingRecordsStatus(t *testing.T) {
	var buf bytes.Buffer
	h := Logging(newLogger(&buf))(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusTeapot)
	}))
	get(h)
	entry := findLog(logLines(t, &buf), "request")
	if entry == nil {
		t.Fatalf("no \"request\" log line, got %q", buf.String())
	}
	for k, want := range map[string]any{"method": "GET", "path": "/orders", "status": float64(418)} {
		if entry[k] != want {
			t.Errorf("log %s = %v, want %v", k, entry[k], want)
		}
	}
	if _, ok := entry["duration"]; !ok {
		t.Error("log has no duration")
	}
}

func TestTimeoutSetsDeadline(t *testing.T) {
	called := false
	h := Timeout(50 * time.Millisecond)(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		called = true
		dl, ok := r.Context().Deadline()
		if !ok {
			t.Error("request context has no deadline")
			return
		}
		if left := time.Until(dl); left <= 0 || left > 50*time.Millisecond {
			t.Errorf("deadline in %v, want within 50ms", left)
		}
	}))
	get(h)
	if !called {
		t.Fatal("handler was not called")
	}
}

// The order of the chain matters: RequestID must run before Logging and Recover
// so they can see the ID, and Recover must sit inside Logging so the 500 is logged.
func TestFullStack(t *testing.T) {
	var buf bytes.Buffer
	logger := newLogger(&buf)
	panicky := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { panic("nil map") })
	h := Chain(panicky,
		RequestID(func() string { return "gen-7" }),
		Logging(logger),
		Recover(logger),
		Timeout(time.Second),
	)

	var rec *httptest.ResponseRecorder
	func() {
		defer func() {
			if v := recover(); v != nil {
				t.Fatalf("panic escaped the chain: %v", v)
			}
		}()
		rec = get(h)
	}()

	if rec.Code != 500 || rec.Header().Get("X-Request-ID") != "gen-7" {
		t.Fatalf("response = %d, X-Request-ID %q; want 500, gen-7", rec.Code, rec.Header().Get("X-Request-ID"))
	}
	lines := logLines(t, &buf)
	req := findLog(lines, "request")
	if req == nil || req["status"] != float64(500) || req["request_id"] != "gen-7" {
		t.Fatalf("request log = %v, want status 500 and request_id gen-7", req)
	}
	if p := findLog(lines, "panic recovered"); p == nil || p["request_id"] != "gen-7" {
		t.Fatalf("panic log = %v, want request_id gen-7", p)
	}
}
