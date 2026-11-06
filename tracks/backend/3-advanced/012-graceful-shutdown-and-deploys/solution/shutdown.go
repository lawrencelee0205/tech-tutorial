// Package solution: stopping a server without dropping requests.
package solution

import (
	"context"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"sync/atomic"
	"time"
)

// Health serves the two probes an orchestrator (e.g. Kubernetes) uses.
//   - Liveness  GET /healthz: 200 "ok" while the process can serve at all.
//     Failing it gets the process restarted.
//   - Readiness GET /readyz: 200 "ready" only when we want traffic, 503 otherwise.
//     Failing it takes the instance out of the load balancer, nothing more.
type Health struct {
	ready atomic.Bool
}

func (h *Health) SetReady(v bool) { h.ready.Store(v) }
func (h *Health) Ready() bool     { return h.ready.Load() }

func (h *Health) Handler() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, r *http.Request) {
		_, _ = io.WriteString(w, "ok") // liveness must not depend on readiness or on dependencies
	})
	mux.HandleFunc("GET /readyz", func(w http.ResponseWriter, r *http.Request) {
		if !h.Ready() {
			http.Error(w, "not ready", http.StatusServiceUnavailable)
			return
		}
		_, _ = io.WriteString(w, "ready")
	})
	return mux
}

// ShutdownConfig controls the drain. Sleep is injectable so tests don't wait.
type ShutdownConfig struct {
	DrainDelay time.Duration // time for load balancers to notice /readyz failing
	Timeout    time.Duration // max time to let in-flight requests finish
	Sleep      func(context.Context, time.Duration) error
}

// Run serves srv on ln until ctx is done (e.g. SIGTERM), then shuts down gracefully:
//
//  1. mark ready before serving; on ctx done mark NOT ready (new traffic stops arriving),
//  2. cfg.Sleep(DrainDelay) while the load balancer catches up (we keep serving),
//  3. srv.Shutdown with a fresh context bounded by cfg.Timeout: stop accepting,
//     wait for in-flight requests to finish.
//
// It returns nil after a clean shutdown, the Serve error if serving fails early,
// or a "shutdown: ..." error wrapping context.DeadlineExceeded if requests were
// still running when Timeout ran out.
func Run(ctx context.Context, srv *http.Server, ln net.Listener, health *Health, cfg ShutdownConfig) error {
	health.SetReady(true)
	serveErr := make(chan error, 1)
	go func() { serveErr <- srv.Serve(ln) }()

	select {
	case err := <-serveErr:
		return fmt.Errorf("serve: %w", err) // failed before any shutdown was requested
	case <-ctx.Done():
	}

	health.SetReady(false)
	// ctx is already cancelled, so the drain and shutdown get their own contexts.
	if err := cfg.Sleep(context.Background(), cfg.DrainDelay); err != nil {
		return err
	}

	shutdownCtx, cancel := context.WithTimeout(context.Background(), cfg.Timeout)
	defer cancel()
	if err := srv.Shutdown(shutdownCtx); err != nil {
		return fmt.Errorf("shutdown: %w", err)
	}
	if err := <-serveErr; !errors.Is(err, http.ErrServerClosed) {
		return fmt.Errorf("serve: %w", err)
	}
	return nil
}
