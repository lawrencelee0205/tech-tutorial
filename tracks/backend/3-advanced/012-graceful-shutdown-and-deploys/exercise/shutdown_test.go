package exercise

import (
	"context"
	"errors"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"
)

func TestHealthProbes(t *testing.T) {
	h := &Health{}
	check := func(path string, want int) {
		t.Helper()
		rec := httptest.NewRecorder()
		h.Handler().ServeHTTP(rec, httptest.NewRequest("GET", path, nil))
		if rec.Code != want {
			t.Fatalf("GET %s = %d, want %d (ready=%v)", path, rec.Code, want, h.Ready())
		}
	}
	check("/healthz", 200)
	check("/readyz", 503) // not ready until told so
	h.SetReady(true)
	check("/readyz", 200)
	h.SetReady(false)
	check("/readyz", 503)
	check("/healthz", 200) // draining is not dead: liveness stays green
}

// wait receives from ch or fails the test after 3s, so a broken Run can't hang the suite.
func wait[T any](t *testing.T, ch chan T, what string) T {
	t.Helper()
	select {
	case v := <-ch:
		return v
	case <-time.After(3 * time.Second):
		t.Fatalf("timed out waiting for %s", what)
	}
	var zero T
	return zero
}

type result struct {
	status int
	body   string
	err    error
}

// harness runs Run on a real loopback listener with one slow endpoint.
type harness struct {
	url      string
	health   *Health
	started  chan struct{}      // a /slow request reached the handler
	release  chan struct{}      // close to let /slow finish
	draining chan time.Duration // the fake Sleep reports the drain delay here
	runErr   chan error
	cancel   context.CancelFunc // plays the role of SIGTERM
}

func start(t *testing.T, shutdownTimeout time.Duration) *harness {
	t.Helper()
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	h := &harness{
		url:      "http://" + ln.Addr().String(),
		health:   &Health{},
		started:  make(chan struct{}, 1),
		release:  make(chan struct{}),
		draining: make(chan time.Duration, 1),
		runErr:   make(chan error, 1),
	}
	mux := http.NewServeMux()
	mux.HandleFunc("/slow", func(w http.ResponseWriter, r *http.Request) {
		h.started <- struct{}{}
		select {
		case <-h.release:
		case <-r.Context().Done(): // srv.Close in cleanup
			return
		}
		_, _ = io.WriteString(w, "done")
	})
	srv := &http.Server{Handler: mux}
	t.Cleanup(func() {
		srv.Close()
		ln.Close()
	})

	cfg := ShutdownConfig{
		DrainDelay: 5 * time.Second, // never really slept: Sleep is fake
		Timeout:    shutdownTimeout,
		Sleep: func(ctx context.Context, d time.Duration) error {
			h.draining <- d
			return nil
		},
	}
	ctx, cancel := context.WithCancel(context.Background())
	h.cancel = cancel
	t.Cleanup(cancel)
	go func() { h.runErr <- Run(ctx, srv, ln, h.health, cfg) }()
	return h
}

func (h *harness) get(path string) chan result {
	out := make(chan result, 1)
	go func() {
		client := &http.Client{Timeout: 5 * time.Second}
		resp, err := client.Get(h.url + path)
		if err != nil {
			out <- result{err: err}
			return
		}
		defer resp.Body.Close()
		b, err := io.ReadAll(resp.Body)
		out <- result{status: resp.StatusCode, body: string(b), err: err}
	}()
	return out
}

func TestRunDrainsInFlightRequests(t *testing.T) {
	h := start(t, 5*time.Second)

	slow := h.get("/slow")
	wait(t, h.started, "the request to reach the handler")
	if !h.health.Ready() {
		t.Fatal("not ready while serving")
	}

	h.cancel() // SIGTERM
	if d := wait(t, h.draining, "Run to start draining"); d != 5*time.Second {
		t.Fatalf("drain sleep = %v, want DrainDelay (5s)", d)
	}
	if h.health.Ready() {
		t.Fatal("still ready while draining: the load balancer keeps sending new traffic")
	}

	close(h.release)
	r := wait(t, slow, "the in-flight response")
	if r.err != nil || r.status != 200 || r.body != "done" {
		t.Fatalf("in-flight request = %d %q (err %v), want 200 \"done\": it was dropped", r.status, r.body, r.err)
	}
	if err := wait(t, h.runErr, "Run to return"); err != nil {
		t.Fatalf("Run = %v, want nil after a clean shutdown", err)
	}
	if r := wait(t, h.get("/slow"), "a request after shutdown"); r.err == nil {
		t.Fatal("server still accepts requests after shutdown")
	}
}

func TestRunShutdownTimeout(t *testing.T) {
	h := start(t, 50*time.Millisecond)

	h.get("/slow") // never released: a request that outlives the shutdown budget
	wait(t, h.started, "the request to reach the handler")
	h.cancel()

	err := wait(t, h.runErr, "Run to return")
	if !errors.Is(err, context.DeadlineExceeded) {
		t.Fatalf("Run = %v, want an error wrapping context.DeadlineExceeded", err)
	}
}

func TestRunReportsServeErrors(t *testing.T) {
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	ln.Close() // serving on a closed listener fails immediately

	cfg := ShutdownConfig{Timeout: time.Second, Sleep: func(context.Context, time.Duration) error { return nil }}
	done := make(chan error, 1)
	go func() { done <- Run(context.Background(), &http.Server{}, ln, &Health{}, cfg) }()
	if err := wait(t, done, "Run to return"); err == nil {
		t.Fatal("Run = nil, want the Serve error (don't swallow startup failures)")
	}
}
