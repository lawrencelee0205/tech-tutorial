// Package solution: the same results as the slow version, with far less work.
package solution

import (
	"slices"
	"strconv"
	"strings"
)

// JoinInts formats ids as decimal numbers separated by sep, e.g. "1,22,333".
//
// One allocation: compute the exact output size, Grow once, and format each
// number into a stack buffer with strconv.AppendInt instead of creating a
// temporary string per number.
func JoinInts(ids []int, sep string) string {
	if len(ids) == 0 {
		return ""
	}
	size := len(sep) * (len(ids) - 1)
	for _, id := range ids {
		size += decimalLen(id)
	}
	var b strings.Builder
	b.Grow(size)
	var scratch [20]byte // big enough for any int64; stays on the stack
	for i, id := range ids {
		if i > 0 {
			b.WriteString(sep)
		}
		b.Write(strconv.AppendInt(scratch[:0], int64(id), 10))
	}
	return b.String() // no copy: Builder hands over its buffer
}

// decimalLen returns the number of bytes strconv uses to format n.
func decimalLen(n int) int {
	l := 1
	if n < 0 {
		l++
		n = -n
	}
	for n >= 10 {
		n /= 10
		l++
	}
	return l
}

// UniqueSorted returns the distinct values of xs in ascending order.
// It must not modify xs.
//
// One allocation: copy, sort in place (slices.Sort is allocation-free),
// then drop adjacent duplicates in place with slices.Compact. No map needed.
func UniqueSorted(xs []int) []int {
	out := make([]int, len(xs))
	copy(out, xs)
	slices.Sort(out)
	return slices.Compact(out)
}
