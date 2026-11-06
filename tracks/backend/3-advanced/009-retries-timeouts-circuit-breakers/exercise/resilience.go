// Package exercise: surviving flaky dependencies without making things worse.
package exercise

import (
	"context"
	"errors"
	"time"
)

// ---- Retries with exponential backoff and jitter ----

// Backoff returns the delay before retry number `attempt` (0-based) using
// "full jitter": a random duration in [0, cap], where cap = base * 2^attempt,
// limited to maxDelay. rnd(n) must return a value in [0, n), like rand.Int63n;
// it is injected so tests are deterministic.
//
// Hint: double d in a loop while i < attempt && d < maxDelay (base<<attempt can
// overflow), cap it, then return time.Duration(rnd(int64(d) + 1)). Guard d <= 0.
func Backoff(attempt int, base, maxDelay time.Duration, rnd func(int64) int64) time.Duration {
	// TODO
	return 0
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
//
// Hint: no sleep after the last attempt. errors.Join(sleepErr, lastErr) wraps both.
// Wrap the final error with fmt.Errorf("gave up after %d attempts: %w", ...).
func Retry(ctx context.Context, p Policy, fn func(context.Context) error) error {
	// TODO
	return nil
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
//
// TODO: fields. You need a sync.Mutex, the config (threshold, cooldown, now),
// and the state: current State, consecutive failures, when it opened, and
// whether the half-open trial call is in flight.
type Breaker struct {
}

func NewBreaker(threshold int, cooldown time.Duration, now func() time.Time) *Breaker {
	// TODO
	return &Breaker{}
}

func (b *Breaker) State() State {
	// TODO
	return Closed
}

// Allow reports whether a call may proceed (nil) or must fail fast (ErrOpen).
//   - Closed: allow.
//   - Open: reject until cooldown has passed since it opened; then switch to
//     HalfOpen and allow this one call as the trial.
//   - HalfOpen: reject while the trial is in flight.
func (b *Breaker) Allow() error {
	// TODO
	return nil
}

// Record reports the result of an allowed call.
//   - Closed: success resets the failure count; the threshold-th consecutive
//     failure opens the breaker.
//   - HalfOpen: success closes the breaker; failure opens it again (full cooldown).
//   - Open: ignore (a slow call that started before the breaker opened).
//
// Hint: a small trip() helper that sets Open, openedAt = b.now(), and resets counters.
func (b *Breaker) Record(err error) {
	// TODO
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
