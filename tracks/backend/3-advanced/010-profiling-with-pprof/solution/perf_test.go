package solution

import (
	"reflect"
	"strconv"
	"strings"
	"testing"
)

// Package-level sinks stop the compiler from optimising the calls away.
var (
	sinkString string
	sinkInts   []int
)

// testIDs returns n deterministic pseudo-random ints in [0, mod).
func testIDs(n, mod int) []int {
	out := make([]int, n)
	for i := range out {
		out[i] = (i * 7919) % mod
	}
	return out
}

// ---- Correctness: must pass before AND after optimising ----

func TestJoinInts(t *testing.T) {
	tests := []struct {
		name string
		ids  []int
		sep  string
		want string
	}{
		{"empty", nil, ",", ""},
		{"one", []int{7}, ",", "7"},
		{"several", []int{1, 22, 333}, ",", "1,22,333"},
		{"negative and zero", []int{-5, 0, 10}, ", ", "-5, 0, 10"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if got := JoinInts(tt.ids, tt.sep); got != tt.want {
				t.Fatalf("JoinInts = %q, want %q", got, tt.want)
			}
		})
	}
}

func TestJoinIntsMatchesReference(t *testing.T) {
	ids := testIDs(1000, 1_000_000)
	ids[3] = -987654321
	parts := make([]string, len(ids))
	for i, id := range ids {
		parts[i] = strconv.Itoa(id)
	}
	if got, want := JoinInts(ids, "|"), strings.Join(parts, "|"); got != want {
		t.Fatalf("JoinInts differs from the reference (len %d vs %d)", len(got), len(want))
	}
}

func TestUniqueSorted(t *testing.T) {
	in := []int{3, 1, 3, 2, 1}
	if got := UniqueSorted(in); !reflect.DeepEqual(got, []int{1, 2, 3}) {
		t.Fatalf("UniqueSorted = %v, want [1 2 3]", got)
	}
	if !reflect.DeepEqual(in, []int{3, 1, 3, 2, 1}) {
		t.Fatalf("UniqueSorted modified its input: %v", in)
	}
	if got := UniqueSorted(nil); len(got) != 0 {
		t.Fatalf("UniqueSorted(nil) = %v, want empty", got)
	}
	big := UniqueSorted(testIDs(1000, 500))
	if len(big) != 500 || big[0] != 0 || big[499] != 499 {
		t.Fatalf("UniqueSorted(1000 values in [0,500)) has len %d", len(big))
	}
}

// ---- Performance budgets ----

func TestJoinIntsAllocs(t *testing.T) {
	if raceEnabled {
		t.Skip("allocation counts are not reliable under -race")
	}
	ids := testIDs(1000, 1_000_000)
	allocs := testing.AllocsPerRun(100, func() { sinkString = JoinInts(ids, ",") })
	if allocs > 2 {
		t.Fatalf("JoinInts: %.0f allocations per call, budget is 2", allocs)
	}
}

func TestUniqueSortedAllocs(t *testing.T) {
	if raceEnabled {
		t.Skip("allocation counts are not reliable under -race")
	}
	xs := testIDs(1000, 500)
	allocs := testing.AllocsPerRun(100, func() { sinkInts = UniqueSorted(xs) })
	if allocs > 2 {
		t.Fatalf("UniqueSorted: %.0f allocations per call, budget is 2", allocs)
	}
}

// ---- Benchmarks: go test -bench=. -benchmem ----

func BenchmarkJoinInts(b *testing.B) {
	ids := testIDs(1000, 1_000_000)
	b.ReportAllocs()
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		sinkString = JoinInts(ids, ",")
	}
}

func BenchmarkUniqueSorted(b *testing.B) {
	xs := testIDs(1000, 500)
	b.ReportAllocs()
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		sinkInts = UniqueSorted(xs)
	}
}
