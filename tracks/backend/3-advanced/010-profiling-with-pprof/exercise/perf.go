// Package exercise: correct but slow. Make it fast without changing the results.
//
// Both functions already pass the correctness tests. The allocation budget
// tests fail. Profile first, then optimise:
//
//	go test -run=^$ -bench=. -benchmem -cpuprofile cpu.out -memprofile mem.out ./3-advanced/010-profiling-with-pprof/exercise/
//	go tool pprof -top cpu.out
//	go tool pprof -sample_index=alloc_space -list JoinInts mem.out
package exercise

import (
	"fmt"
	"sort"
)

// JoinInts formats ids as decimal numbers separated by sep, e.g. "1,22,333".
//
// TODO: budget is 2 allocations per call for 1000 ids.
// Why it's slow: each += copies the whole string so far (O(n²) bytes) and
// allocates; fmt.Sprintf boxes the int into an interface and allocates too.
// Hint: strings.Builder + Grow with the exact size, strconv.AppendInt into a
// [20]byte scratch buffer.
func JoinInts(ids []int, sep string) string {
	s := ""
	for i, id := range ids {
		if i > 0 {
			s += sep
		}
		s += fmt.Sprintf("%d", id)
	}
	return s
}

// UniqueSorted returns the distinct values of xs in ascending order.
// It must not modify xs.
//
// TODO: budget is 2 allocations per call for 1000 values.
// Why it's slow: the map grows (and allocates) repeatedly, append grows the
// slice repeatedly, and sort.Slice with a closure is slower than a typed sort.
// Hint: copy xs, slices.Sort, slices.Compact.
func UniqueSorted(xs []int) []int {
	seen := map[int]bool{}
	var out []int
	for _, x := range xs {
		if !seen[x] {
			seen[x] = true
			out = append(out, x)
		}
	}
	sort.Slice(out, func(i, j int) bool { return out[i] < out[j] })
	return out
}
