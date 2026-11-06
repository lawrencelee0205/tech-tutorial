// Package exercise: stopping work nobody is waiting for any more.
package exercise

import (
	"context"
	"errors"
)

// ErrClosed is returned by Recv when the channel is closed.
var ErrClosed = errors.New("channel closed")

// Recv waits for a value from ch, but gives up when ctx is done.
// It returns ErrClosed if ch is closed and ctx.Err() if ctx ends first.
// Hint: a select with `case v, ok := <-ch:` and `case <-ctx.Done():`.
func Recv[T any](ctx context.Context, ch <-chan T) (T, error) {
	var zero T
	// TODO
	return zero, nil
}

// FetchAll calls fetch for every id concurrently and returns the results in order.
// On the first error it cancels the context passed to the other calls and returns
// that error wrapped with its id ("fetch <id>: ..."). It must not return until every
// goroutine it started has finished, so it never leaks goroutines.
//
// Hint: ctx, cancel := context.WithCancel(ctx); defer cancel().
// A sync.WaitGroup for the goroutines, and a sync.Once that records the first
// error and calls cancel().
func FetchAll(ctx context.Context, ids []string, fetch func(context.Context, string) (string, error)) ([]string, error) {
	// TODO
	return nil, nil
}

// FirstSuccess runs all calls concurrently and returns the first successful result,
// cancelling the rest (a "hedged" request). If every call fails it returns all the
// errors joined (errors.Join). If ctx ends first it returns ctx.Err().
// Losing calls must never block forever trying to report their result.
//
// Hint: a results channel buffered to len(calls) (why buffered?), then loop
// len(calls) times selecting on results and ctx.Done(). `defer cancel()` stops the losers.
func FirstSuccess(ctx context.Context, calls ...func(context.Context) (string, error)) (string, error) {
	// TODO
	return "", nil
}
