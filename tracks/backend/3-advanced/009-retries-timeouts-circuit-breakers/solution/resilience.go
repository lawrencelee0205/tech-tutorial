// Package solution: surviving flaky dependencies without making things worse.
package solution

import (
	"context"
	"errors"
	"fmt"
	"sync"
	"time"
)

// ---- Retries with exponential backoff and jitter ----

// Backoff returns the delay before retry number `attempt` (0-based) using
// "full jitter": a random duration in [0, cap], where cap = base * 2^attempt,
// limited to maxDelay. rnd(n) must return a value in [0, n), like rand.Int63n;
// it is injected so tests are deterministic.
func Backoff(attempt int, base, maxDelay time.Duration, rnd func(int64) int64) time.Duration {
	d := base
	for i := 0; i < attempt && d < maxDelay; i++ {
		d *= 2 // doubling in a loop can't overflow the way base<<attempt can
	}
	if d > maxDelay {
		d = maxDelay
	}
	if d <= 0 {
		return 0
	}
	return time.Duration(rnd(int64(d) + 1))
}

// SleepCtx sleeps for d or until ctx is done. (Given.)
func SleepCtx(ctx context.Context, d time.Duration) error {
	t := time.NewTimer(d)
	defer t.Stop()
	select {
	case <-t.C:
		return nil
	case <-ctx.Done():
		return ctx.Err()
	}
}

// Policy configures Retry. Rand and Sleep are injectable for tests;
// in production use rand.Int63n and SleepCtx.
type Policy struct {
	MaxAttempts int // total calls, including the first
	BaseDelay   time.Duration
	MaxDelay    time.Duration
	Rand        func(int64) int64
	Sleep       func(context.Context, time.Duration) error
}

// Permanent marks err as not worth retrying (bad input, 4xx, auth failure). (Given.)
func Permanent(err error) error { return &permanentError{err} }

type permanentError struct{ err error }

func (e *permanentError) Error() string { return e.err.Error() }
func (e *permanentError) Unwrap() error { return e.err }

// IsPermanent reports whether err was marked with Permanent. (Given.)
func IsPermanent(err error) bool {
	var pe *permanentError
	return errors.As(err, &pe)
}

// Retry calls fn until it succeeds, returns a Permanent error, or MaxAttempts
// calls have been made. Between attempts it sleeps p.Sleep(ctx, Backoff(attempt, ...)).
// If the sleep fails (ctx cancelled), it stops and returns an error wrapping both
// the sleep error and the last fn error. Only retry operations that are idempotent!
func Retry(ctx context.Context, p Policy, fn func(context.Context) error) error {
	if p.MaxAttempts < 1 {
		p.MaxAttempts = 1
	}
	var err error
	for attempt := 0; attempt < p.MaxAttempts; attempt++ {
		if err = fn(ctx); err == nil {
			return nil
		}
		if IsPermanent(err) {
			return err
		}
		if attempt == p.MaxAttempts-1 {
			break // no sleep after the last attempt
		}
		if serr := p.Sleep(ctx, Backoff(attempt, p.BaseDelay, p.MaxDelay, p.Rand)); serr != nil {
			return fmt.Errorf("retry stopped after %d attempts: %w", attempt+1, errors.Join(serr, err))
		}
	}
	return fmt.Errorf("gave up after %d attempts: %w", p.MaxAttempts, err)
}

// ---- Circuit breaker ----

type State int

const (
	Closed   State = iota // normal: calls go through, consecutive failures are counted
	Open                  // failing fast: calls are rejected until the cooldown passes
	HalfOpen              // probing: exactly one trial call is allowed through
)

func (s State) String() string {
	return [...]string{"closed", "open", "half-open"}[s]
}

// ErrOpen is returned by Allow when the breaker rejects a call.
var ErrOpen = errors.New("circuit breaker is open")

// Breaker is a consecutive-failure circuit breaker. It is safe for concurrent use.
// now is injected so tests can move time forward without sleeping.
type Breaker struct {
	mu        sync.Mutex
	threshold int
	cooldown  time.Duration
	now       func() time.Time

	state         State
	failures      int
	openedAt      time.Time
	trialInFlight bool
}

func NewBreaker(threshold int, cooldown time.Duration, now func() time.Time) *Breaker {
	return &Breaker{threshold: threshold, cooldown: cooldown, now: now}
}

func (b *Breaker) State() State {
	b.mu.Lock()
	defer b.mu.Unlock()
	return b.state
}

// Allow reports whether a call may proceed (nil) or must fail fast (ErrOpen).
//   - Closed: allow.
//   - Open: reject until cooldown has passed since it opened; then switch to
//     HalfOpen and allow this one call as the trial.
//   - HalfOpen: reject while the trial is in flight.
func (b *Breaker) Allow() error {
	b.mu.Lock()
	defer b.mu.Unlock()
	switch b.state {
	case Closed:
		return nil
	case Open:
		if b.now().Sub(b.openedAt) < b.cooldown {
			return ErrOpen
		}
		b.state = HalfOpen
		b.trialInFlight = true
		return nil
	default: // HalfOpen
		if b.trialInFlight {
			return ErrOpen
		}
		b.trialInFlight = true
		return nil
	}
}

// Record reports the result of an allowed call.
//   - Closed: success resets the failure count; the threshold-th consecutive
//     failure opens the breaker.
//   - HalfOpen: success closes the breaker; failure opens it again (full cooldown).
//   - Open: ignore (a slow call that started before the breaker opened).
func (b *Breaker) Record(err error) {
	b.mu.Lock()
	defer b.mu.Unlock()
	switch b.state {
	case Closed:
		if err == nil {
			b.failures = 0
			return
		}
		b.failures++
		if b.failures >= b.threshold {
			b.trip()
		}
	case HalfOpen:
		if err == nil {
			b.state = Closed
			b.failures = 0
			b.trialInFlight = false
			return
		}
		b.trip()
	}
}

// trip opens the breaker. Callers must hold b.mu.
func (b *Breaker) trip() {
	b.state = Open
	b.openedAt = b.now()
	b.failures = 0
	b.trialInFlight = false
}

// Do runs fn through the breaker. (Given.)
func (b *Breaker) Do(fn func() error) error {
	if err := b.Allow(); err != nil {
		return err
	}
	err := fn()
	b.Record(err)
	return err
}
