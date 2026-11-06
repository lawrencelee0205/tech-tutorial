package solution

import (
	"context"
	"errors"
	"reflect"
	"sync"
	"testing"
	"time"
)

func maxJitter(n int64) int64  { return n - 1 } // always the top of [0, n): the cap itself
func zeroJitter(n int64) int64 { return 0 }

func TestBackoffDoublesAndCaps(t *testing.T) {
	base, maxDelay := 100*time.Millisecond, time.Second
	want := []time.Duration{100, 200, 400, 800, 1000, 1000}
	for attempt, w := range want {
		if got := Backoff(attempt, base, maxDelay, maxJitter); got != w*time.Millisecond {
			t.Errorf("Backoff(%d) = %v, want %v", attempt, got, w*time.Millisecond)
		}
	}
	if got := Backoff(500, base, maxDelay, maxJitter); got != maxDelay {
		t.Errorf("Backoff(500) = %v, want %v (and no overflow)", got, maxDelay)
	}
}

func TestBackoffFullJitter(t *testing.T) {
	if got := Backoff(3, 100*time.Millisecond, time.Second, zeroJitter); got != 0 {
		t.Errorf("Backoff with zero jitter = %v, want 0", got)
	}
	var asked int64
	Backoff(1, 100*time.Millisecond, time.Second, func(n int64) int64 { asked = n; return 0 })
	if want := int64(200*time.Millisecond) + 1; asked != want {
		t.Errorf("rnd called with %d, want %d (so the result is in [0, cap])", asked, want)
	}
}

// recordingSleep is a fake Sleep: it records the delays and returns err without sleeping.
type recordingSleep struct {
	delays []time.Duration
	err    error
}

func (s *recordingSleep) Sleep(ctx context.Context, d time.Duration) error {
	s.delays = append(s.delays, d)
	return s.err
}

func policy(s *recordingSleep, attempts int) Policy {
	return Policy{MaxAttempts: attempts, BaseDelay: 100 * time.Millisecond, MaxDelay: time.Second, Rand: maxJitter, Sleep: s.Sleep}
}

var errTemp = errors.New("503 unavailable")

func TestRetrySucceedsAfterFailures(t *testing.T) {
	s := &recordingSleep{}
	calls := 0
	err := Retry(context.Background(), policy(s, 5), func(context.Context) error {
		calls++
		if calls < 3 {
			return errTemp
		}
		return nil
	})
	if err != nil || calls != 3 {
		t.Fatalf("Retry = %v after %d calls, want nil after 3", err, calls)
	}
	if want := []time.Duration{100 * time.Millisecond, 200 * time.Millisecond}; !reflect.DeepEqual(s.delays, want) {
		t.Fatalf("slept %v, want %v", s.delays, want)
	}
}

func TestRetryGivesUp(t *testing.T) {
	s := &recordingSleep{}
	calls := 0
	err := Retry(context.Background(), policy(s, 4), func(context.Context) error { calls++; return errTemp })
	if !errors.Is(err, errTemp) || calls != 4 || len(s.delays) != 3 {
		t.Fatalf("Retry = %v, calls %d, sleeps %d; want errTemp, 4 calls, 3 sleeps (none after the last)", err, calls, len(s.delays))
	}
}

func TestRetryStopsOnPermanent(t *testing.T) {
	s := &recordingSleep{}
	errBad := errors.New("400 bad request")
	calls := 0
	err := Retry(context.Background(), policy(s, 5), func(context.Context) error { calls++; return Permanent(errBad) })
	if !errors.Is(err, errBad) || calls != 1 || len(s.delays) != 0 {
		t.Fatalf("Retry = %v, calls %d; want errBad after 1 call", err, calls)
	}
}

func TestRetryStopsWhenSleepIsCancelled(t *testing.T) {
	s := &recordingSleep{err: context.Canceled}
	calls := 0
	err := Retry(context.Background(), policy(s, 5), func(context.Context) error { calls++; return errTemp })
	if !errors.Is(err, context.Canceled) || !errors.Is(err, errTemp) || calls != 1 {
		t.Fatalf("Retry = %v, calls %d; want an error wrapping context.Canceled and errTemp after 1 call", err, calls)
	}
}

// fakeClock lets tests move time forward instantly.
type fakeClock struct{ t time.Time }

func (c *fakeClock) Now() time.Time          { return c.t }
func (c *fakeClock) Advance(d time.Duration) { c.t = c.t.Add(d) }

var errDown = errors.New("downstream down")

func TestBreakerOpensAfterThreshold(t *testing.T) {
	clk := &fakeClock{t: time.Unix(0, 0)}
	b := NewBreaker(3, 10*time.Second, clk.Now)

	b.Record(errDown)
	b.Record(errDown)
	b.Record(nil) // a success resets the count: failures must be consecutive
	b.Record(errDown)
	b.Record(errDown)
	if b.State() != Closed || b.Allow() != nil {
		t.Fatalf("state = %v after 2 consecutive failures, want closed", b.State())
	}
	b.Record(errDown)
	if b.State() != Open {
		t.Fatalf("state = %v after 3 consecutive failures, want open", b.State())
	}
	if err := b.Allow(); !errors.Is(err, ErrOpen) {
		t.Fatalf("Allow while open = %v, want ErrOpen", err)
	}
}

func TestBreakerHalfOpenRecovery(t *testing.T) {
	clk := &fakeClock{t: time.Unix(0, 0)}
	b := NewBreaker(1, 10*time.Second, clk.Now)
	b.Record(errDown) // threshold 1: open

	clk.Advance(10*time.Second - time.Nanosecond)
	if err := b.Allow(); !errors.Is(err, ErrOpen) {
		t.Fatalf("Allow before cooldown = %v, want ErrOpen", err)
	}
	clk.Advance(time.Nanosecond)
	if err := b.Allow(); err != nil || b.State() != HalfOpen {
		t.Fatalf("after cooldown: Allow = %v, state %v; want nil, half-open", err, b.State())
	}
	if err := b.Allow(); !errors.Is(err, ErrOpen) {
		t.Fatalf("second Allow while the trial is in flight = %v, want ErrOpen", err)
	}
	b.Record(nil)
	if b.State() != Closed || b.Allow() != nil {
		t.Fatalf("state after a successful trial = %v, want closed", b.State())
	}
}

func TestBreakerHalfOpenFailureReopens(t *testing.T) {
	clk := &fakeClock{t: time.Unix(0, 0)}
	b := NewBreaker(1, 10*time.Second, clk.Now)
	b.Record(errDown)
	clk.Advance(10 * time.Second)

	if err := b.Do(func() error { return errDown }); !errors.Is(err, errDown) {
		t.Fatalf("trial call = %v, want errDown", err)
	}
	if b.State() != Open {
		t.Fatalf("state after a failed trial = %v, want open", b.State())
	}
	clk.Advance(5 * time.Second)
	if err := b.Allow(); !errors.Is(err, ErrOpen) {
		t.Fatalf("Allow 5s after re-opening = %v, want ErrOpen (a full cooldown again)", err)
	}
}

// Run with -race: the breaker is shared by every request goroutine.
func TestBreakerConcurrent(t *testing.T) {
	clk := &fakeClock{t: time.Unix(0, 0)}
	b := NewBreaker(5, time.Second, clk.Now)
	var wg sync.WaitGroup
	for i := 0; i < 50; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			_ = b.Do(func() error {
				if i%2 == 0 {
					return errDown
				}
				return nil
			})
			_ = b.State()
		}()
	}
	wg.Wait()
}
