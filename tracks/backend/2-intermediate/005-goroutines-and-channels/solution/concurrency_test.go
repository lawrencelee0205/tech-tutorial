package solution

import (
	"errors"
	"reflect"
	"sort"
	"strconv"
	"sync/atomic"
	"testing"
	"time"
)

// enter marks one more task as active and records the peak concurrency seen.
func enter(active, peak *atomic.Int32) {
	n := active.Add(1)
	for {
		p := peak.Load()
		if n <= p || peak.CompareAndSwap(p, n) {
			return
		}
	}
}

func TestMapKeepsOrder(t *testing.T) {
	in := []int{1, 2, 3, 4, 5, 6, 7, 8, 9, 10}
	got := Map(in, 3, func(x int) int { return x * x })
	want := []int{1, 4, 9, 16, 25, 36, 49, 64, 81, 100}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("Map = %v, want %v", got, want)
	}
	if strs := Map([]int{1, 2, 3}, 2, strconv.Itoa); !reflect.DeepEqual(strs, []string{"1", "2", "3"}) {
		t.Fatalf("Map(Itoa) = %v", strs)
	}
}

func TestMapBoundsConcurrency(t *testing.T) {
	var active, peak atomic.Int32
	Map(make([]int, 40), 4, func(x int) int {
		enter(&active, &peak)
		time.Sleep(time.Millisecond) // simulated I/O, so workers overlap
		active.Add(-1)
		return x
	})
	if p := peak.Load(); p > 4 {
		t.Fatalf("peak concurrency = %d, want <= 4 workers", p)
	} else if p < 2 {
		t.Fatalf("peak concurrency = %d: Map does not seem to run in parallel", p)
	}
}

// gen returns a closed, buffered channel holding vals.
func gen(vals ...int) <-chan int {
	c := make(chan int, len(vals))
	for _, v := range vals {
		c <- v
	}
	close(c)
	return c
}

func TestMergeCollectsAllAndCloses(t *testing.T) {
	var got []int
	for v := range Merge(gen(1, 2), gen(3), gen(), gen(4, 5, 6)) { // range ends only if Merge closes its output
		got = append(got, v)
	}
	sort.Ints(got) // fan-in does not preserve order across inputs
	if want := []int{1, 2, 3, 4, 5, 6}; !reflect.DeepEqual(got, want) {
		t.Fatalf("Merge = %v, want %v", got, want)
	}
}

func TestGroupWaitsForAll(t *testing.T) {
	g := NewGroup(4)
	var done atomic.Int32
	for i := 0; i < 10; i++ {
		g.Go(func() error {
			time.Sleep(time.Millisecond)
			done.Add(1)
			return nil
		})
	}
	if err := g.Wait(); err != nil {
		t.Fatalf("Wait = %v, want nil", err)
	}
	if n := done.Load(); n != 10 {
		t.Fatalf("%d tasks finished before Wait returned, want 10", n)
	}
}

func TestGroupReturnsError(t *testing.T) {
	errBoom := errors.New("boom")
	g := NewGroup(2)
	for i := 0; i < 5; i++ {
		g.Go(func() error { return nil })
	}
	g.Go(func() error { return errBoom })
	if err := g.Wait(); !errors.Is(err, errBoom) {
		t.Fatalf("Wait = %v, want errBoom", err)
	}
}

func TestGroupLimit(t *testing.T) {
	g := NewGroup(3)
	var active, peak atomic.Int32
	for i := 0; i < 20; i++ {
		g.Go(func() error {
			enter(&active, &peak)
			time.Sleep(time.Millisecond)
			active.Add(-1)
			return nil
		})
	}
	_ = g.Wait()
	if p := peak.Load(); p > 3 {
		t.Fatalf("peak concurrency = %d, want <= 3", p)
	} else if p < 2 {
		t.Fatalf("peak concurrency = %d: tasks do not seem to run concurrently", p)
	}
}
