package solution

import (
	"context"
	"errors"
	"reflect"
	"strings"
	"sync"
	"testing"
	"time"
)

func TestRecv(t *testing.T) {
	ch := make(chan int, 1)
	ch <- 42
	if v, err := Recv(context.Background(), ch); v != 42 || err != nil {
		t.Fatalf("Recv = %d, %v; want 42, nil", v, err)
	}

	close(ch)
	if _, err := Recv(context.Background(), ch); !errors.Is(err, ErrClosed) {
		t.Fatalf("Recv(closed) error = %v, want ErrClosed", err)
	}

	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if _, err := Recv(ctx, make(chan int)); !errors.Is(err, context.Canceled) {
		t.Fatalf("Recv(cancelled ctx) error = %v, want context.Canceled", err)
	}

	ctx, cancel = context.WithTimeout(context.Background(), 10*time.Millisecond)
	defer cancel()
	if _, err := Recv(ctx, make(chan int)); !errors.Is(err, context.DeadlineExceeded) {
		t.Fatalf("Recv(expired ctx) error = %v, want context.DeadlineExceeded", err)
	}
}

func TestFetchAllSuccess(t *testing.T) {
	fetch := func(ctx context.Context, id string) (string, error) {
		return strings.ToUpper(id), nil
	}
	got, err := FetchAll(context.Background(), []string{"a", "b", "c"}, fetch)
	if err != nil || !reflect.DeepEqual(got, []string{"A", "B", "C"}) {
		t.Fatalf("FetchAll = %v, %v; want [A B C], nil", got, err)
	}
}

func TestFetchAllCancelsOnFirstError(t *testing.T) {
	errBoom := errors.New("boom")
	// Safety net: if cancellation is broken, the slow calls give up after 2s instead of hanging.
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
	defer cancel()

	var mu sync.Mutex
	var slowErrs []error
	fetch := func(ctx context.Context, id string) (string, error) {
		if id == "bad" {
			return "", errBoom
		}
		<-ctx.Done() // a slow call that only stops when cancelled
		mu.Lock()
		slowErrs = append(slowErrs, ctx.Err())
		mu.Unlock()
		return "", ctx.Err()
	}

	_, err := FetchAll(ctx, []string{"slow1", "bad", "slow2"}, fetch)
	if !errors.Is(err, errBoom) || !strings.Contains(err.Error(), "fetch bad") {
		t.Fatalf("FetchAll error = %v, want \"fetch bad: boom\"", err)
	}
	// FetchAll waited for its goroutines, so both slow calls have already returned.
	mu.Lock()
	defer mu.Unlock()
	if len(slowErrs) != 2 {
		t.Fatalf("%d slow calls finished before FetchAll returned, want 2 (goroutine leak?)", len(slowErrs))
	}
	for _, e := range slowErrs {
		if !errors.Is(e, context.Canceled) {
			t.Fatalf("slow call saw %v, want context.Canceled (cancel on first error)", e)
		}
	}
}

func TestFirstSuccessCancelsLosers(t *testing.T) {
	loserSaw := make(chan error, 1)
	fast := func(ctx context.Context) (string, error) { return "fast", nil }
	slow := func(ctx context.Context) (string, error) {
		<-ctx.Done()
		loserSaw <- ctx.Err()
		return "", ctx.Err()
	}

	got, err := FirstSuccess(context.Background(), slow, fast)
	if got != "fast" || err != nil {
		t.Fatalf("FirstSuccess = %q, %v; want fast, nil", got, err)
	}
	select {
	case e := <-loserSaw:
		if !errors.Is(e, context.Canceled) {
			t.Fatalf("loser saw %v, want context.Canceled", e)
		}
	case <-time.After(2 * time.Second):
		t.Fatal("the slow call was never cancelled")
	}
}

func TestFirstSuccessAllFail(t *testing.T) {
	errA, errB := errors.New("a down"), errors.New("b down")
	_, err := FirstSuccess(context.Background(),
		func(context.Context) (string, error) { return "", errA },
		func(context.Context) (string, error) { return "", errB },
	)
	if !errors.Is(err, errA) || !errors.Is(err, errB) {
		t.Fatalf("FirstSuccess error = %v, want both errA and errB (errors.Join)", err)
	}
}

func TestFirstSuccessParentCancelled(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	block := func(ctx context.Context) (string, error) { <-ctx.Done(); return "", ctx.Err() }
	if _, err := FirstSuccess(ctx, block, block); !errors.Is(err, context.Canceled) {
		t.Fatalf("FirstSuccess error = %v, want context.Canceled", err)
	}
}
