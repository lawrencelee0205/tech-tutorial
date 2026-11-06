// Package solution: the three concurrency shapes you use most in backends.
package solution

import "sync"

// Map applies fn to every input using at most `workers` goroutines (a worker
// pool) and returns the results in input order. workers < 1 is treated as 1.
func Map[T, R any](inputs []T, workers int, fn func(T) R) []R {
	if workers < 1 {
		workers = 1
	}
	results := make([]R, len(inputs))
	jobs := make(chan int)

	var wg sync.WaitGroup
	for w := 0; w < workers; w++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for i := range jobs {
				results[i] = fn(inputs[i]) // each index is written by exactly one goroutine: no race
			}
		}()
	}
	for i := range inputs {
		jobs <- i
	}
	close(jobs) // ends the workers' range loops
	wg.Wait()
	return results
}

// Merge fans in: it forwards every value from every input channel to one output
// channel, and closes the output once all inputs are closed and drained.
func Merge[T any](chans ...<-chan T) <-chan T {
	out := make(chan T)
	var wg sync.WaitGroup
	wg.Add(len(chans))
	for _, c := range chans {
		go func(c <-chan T) {
			defer wg.Done()
			for v := range c {
				out <- v
			}
		}(c)
	}
	go func() {
		wg.Wait()
		close(out) // only the sender side closes, and only once
	}()
	return out
}

// Group runs tasks concurrently, at most `limit` at a time, and reports the
// first error. It is a hand-rolled version of golang.org/x/sync/errgroup.
type Group struct {
	wg   sync.WaitGroup
	sem  chan struct{} // a buffered channel used as a counting semaphore
	once sync.Once
	err  error
}

// NewGroup returns a Group that runs at most limit tasks at once (limit < 1 means 1).
func NewGroup(limit int) *Group {
	if limit < 1 {
		limit = 1
	}
	return &Group{sem: make(chan struct{}, limit)}
}

// Go starts fn in a new goroutine. It blocks while `limit` tasks are already
// running, which gives the caller backpressure instead of unbounded goroutines.
func (g *Group) Go(fn func() error) {
	g.sem <- struct{}{}
	g.wg.Add(1)
	go func() {
		defer func() {
			<-g.sem
			g.wg.Done()
		}()
		if err := fn(); err != nil {
			g.once.Do(func() { g.err = err })
		}
	}()
}

// Wait blocks until every task has finished and returns the first error, if any.
func (g *Group) Wait() error {
	g.wg.Wait()
	return g.err // safe: wg.Wait happens-after every write to g.err
}
