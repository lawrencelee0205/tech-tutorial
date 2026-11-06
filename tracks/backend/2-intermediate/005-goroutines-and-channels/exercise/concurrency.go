// Package exercise: the three concurrency shapes you use most in backends.
package exercise

// Map applies fn to every input using at most `workers` goroutines (a worker
// pool) and returns the results in input order. workers < 1 is treated as 1.
//
// Hint: results := make([]R, len(inputs)); send indexes on a jobs channel;
// start `workers` goroutines that range over jobs; close(jobs); wg.Wait().
// Writing to different indexes of a slice from different goroutines is safe.
func Map[T, R any](inputs []T, workers int, fn func(T) R) []R {
	// TODO
	return nil
}

// Merge fans in: it forwards every value from every input channel to one output
// channel, and closes the output once all inputs are closed and drained.
//
// Hint: one goroutine per input; a WaitGroup; one extra goroutine that does
// wg.Wait() then close(out). Never close a channel from the receiving side.
func Merge[T any](chans ...<-chan T) <-chan T {
	// TODO: replace this. It returns a closed channel so the tests fail instead of hanging.
	out := make(chan T)
	close(out)
	return out
}

// Group runs tasks concurrently, at most `limit` at a time, and reports the
// first error. It is a hand-rolled version of golang.org/x/sync/errgroup.
// TODO: fields. You need a sync.WaitGroup, a semaphore (chan struct{} with
// capacity limit), a sync.Once and the first error.
type Group struct {
}

// NewGroup returns a Group that runs at most limit tasks at once (limit < 1 means 1).
func NewGroup(limit int) *Group {
	// TODO
	return &Group{}
}

// Go starts fn in a new goroutine. It blocks while `limit` tasks are already
// running, which gives the caller backpressure instead of unbounded goroutines.
// Hint: acquire with g.sem <- struct{}{}, release with <-g.sem in a defer.
func (g *Group) Go(fn func() error) {
	// TODO
}

// Wait blocks until every task has finished and returns the first error, if any.
func (g *Group) Wait() error {
	// TODO
	return nil
}
