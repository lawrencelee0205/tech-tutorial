// Package solution: stopping work nobody is waiting for any more.
package solution

import (
	"context"
	"errors"
	"fmt"
	"sync"
)

// ErrClosed is returned by Recv when the channel is closed.
var ErrClosed = errors.New("channel closed")

// Recv waits for a value from ch, but gives up when ctx is done.
// It returns ErrClosed if ch is closed and ctx.Err() if ctx ends first.
func Recv[T any](ctx context.Context, ch <-chan T) (T, error) {
	var zero T
	select {
	case v, ok := <-ch:
		if !ok {
			return zero, ErrClosed
		}
		return v, nil
	case <-ctx.Done():
		return zero, ctx.Err()
	}
}

// FetchAll calls fetch for every id concurrently and returns the results in order.
// On the first error it cancels the context passed to the other calls and returns
// that error wrapped with its id ("fetch <id>: ..."). It must not return until every
// goroutine it started has finished, so it never leaks goroutines.
func FetchAll(ctx context.Context, ids []string, fetch func(context.Context, string) (string, error)) ([]string, error) {
	ctx, cancel := context.WithCancel(ctx)
	defer cancel() // always release the context's resources

	results := make([]string, len(ids))
	var (
		wg       sync.WaitGroup
		once     sync.Once
		firstErr error
	)
	for i, id := range ids {
		wg.Add(1)
		go func() {
			defer wg.Done()
			res, err := fetch(ctx, id)
			if err != nil {
				once.Do(func() {
					firstErr = fmt.Errorf("fetch %s: %w", id, err)
					cancel() // tell everyone else to stop
				})
				return
			}
			results[i] = res
		}()
	}
	wg.Wait()
	if firstErr != nil {
		return nil, firstErr
	}
	return results, nil
}

// FirstSuccess runs all calls concurrently and returns the first successful result,
// cancelling the rest (a "hedged" request). If every call fails it returns all the
// errors joined (errors.Join). If ctx ends first it returns ctx.Err().
// Losing calls must never block forever trying to report their result.
func FirstSuccess(ctx context.Context, calls ...func(context.Context) (string, error)) (string, error) {
	if len(calls) == 0 {
		return "", errors.New("no calls")
	}
	ctx, cancel := context.WithCancel(ctx)
	defer cancel() // cancels the losers when we return

	type result struct {
		val string
		err error
	}
	results := make(chan result, len(calls)) // buffered: every sender can finish even if nobody reads
	for _, call := range calls {
		go func() {
			v, err := call(ctx)
			results <- result{v, err}
		}()
	}

	var errs []error
	for range calls {
		select {
		case r := <-results:
			if r.err == nil {
				return r.val, nil
			}
			errs = append(errs, r.err)
		case <-ctx.Done():
			return "", ctx.Err()
		}
	}
	return "", errors.Join(errs...)
}
