//go:build race

package exercise

// raceEnabled lets alloc tests skip under -race, where instrumentation changes allocation counts.
const raceEnabled = true
