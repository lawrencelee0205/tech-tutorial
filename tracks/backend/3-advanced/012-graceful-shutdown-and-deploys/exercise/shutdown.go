// Package exercise: stopping a server without dropping requests.
package exercise

import (
	"context"
	"net"
	"net/http"
	"time"
)

// Health serves the two probes an orchestrator (e.g. Kubernetes) uses.
//   - Liveness  GET /healthz: 200 "ok" while the process can serve at all.
//     Failing it gets the process restarted.
//   - Readiness GET /readyz: 200 "ready" only when we want traffic, 503 otherwise.
//     Failing it takes the instance out of the load balancer, nothing more.
//
// TODO: a field holding the ready flag. It is read by request goroutines and
// written by Run, so use sync/atomic's atomic.Bool.
type Health struct {
}

func (h *Health) SetReady(v bool) {
	// TODO
}

func (h *Health) Ready() bool {
	// TODO
	return false
}

func (h *Health) Handler() http.Handler {
	mux := http.NewServeMux()
	// TODO: register "GET /healthz" and "GET /readyz".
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
//
// Hints:
//   - go func() { serveErr <- srv.Serve(ln) }() with a buffered serveErr channel,
//     then select on serveErr and ctx.Done().
//   - ctx is already cancelled when you shut down: derive the shutdown context
//     from context.Background(), not from ctx.
//   - After a successful Shutdown, Serve returns http.ErrServerClosed: that is not an error.
func Run(ctx context.Context, srv *http.Server, ln net.Listener, health *Health, cfg ShutdownConfig) error {
	// TODO
	return nil
}
