package solution

import (
	"errors"
	"os"
	"reflect"
	"strings"
	"testing"
)

// Table-driven test: one table, one loop, one t.Run per row.
// Adding a case is one line. Run a single row with:
//
//	go test -run 'TestSlugify/collapses_runs' ./...
func TestSlugify(t *testing.T) {
	tests := []struct {
		name string
		in   string
		want string
	}{
		{"simple", "Hello World", "hello-world"},
		{"punctuation", "Hello, World!", "hello-world"},
		{"trims separators", "  --Go 1.23--  ", "go-1-23"},
		{"collapses runs", "a   b___c", "a-b-c"},
		{"keeps digits", "100% Go", "100-go"},
		{"empty", "", ""},
		{"only symbols", "!!!", ""},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if got := Slugify(tt.in); got != tt.want {
				t.Errorf("Slugify(%q) = %q, want %q", tt.in, got, tt.want)
			}
		})
	}
}

// A fake: a tiny in-memory implementation of the interface.
// It also records calls, so tests can assert on behaviour, not just output.
type fakeRates struct {
	rates map[string]float64
	calls int
}

func (f *fakeRates) Rate(currency string) (float64, error) {
	f.calls++
	r, ok := f.rates[currency]
	if !ok {
		return 0, ErrUnknownCurrency
	}
	return r, nil
}

var _ RateSource = (*fakeRates)(nil) // compile-time interface check

func TestConvert(t *testing.T) {
	fake := &fakeRates{rates: map[string]float64{"EUR": 0.9, "HALF": 0.5}}

	t.Run("converts", func(t *testing.T) {
		got, err := Convert(fake, 1000, "EUR")
		if err != nil || got != 900 {
			t.Fatalf("Convert(1000, EUR) = %d, %v; want 900, nil", got, err)
		}
	})
	t.Run("rounds to nearest cent", func(t *testing.T) {
		got, err := Convert(fake, 999, "HALF")
		if err != nil || got != 500 {
			t.Fatalf("Convert(999, HALF) = %d, %v; want 500, nil", got, err)
		}
	})
	t.Run("USD skips the lookup", func(t *testing.T) {
		before := fake.calls
		got, err := Convert(fake, 1234, "USD")
		if err != nil || got != 1234 {
			t.Fatalf("Convert(1234, USD) = %d, %v; want 1234, nil", got, err)
		}
		if fake.calls != before {
			t.Fatalf("USD made %d rate lookups, want 0", fake.calls-before)
		}
	})
	t.Run("wraps lookup errors", func(t *testing.T) {
		_, err := Convert(fake, 1000, "XYZ")
		if !errors.Is(err, ErrUnknownCurrency) {
			t.Fatalf("err = %v, want wrapping ErrUnknownCurrency", err)
		}
		if err != nil && !strings.Contains(err.Error(), "XYZ") {
			t.Fatalf("err = %q, want it to mention the currency", err)
		}
	})
}

// t.Helper() makes failures point at the caller's line, not this one.
// t.Cleanup runs after the test (and its subtests) finish.
func openTestdata(t *testing.T, name string) *os.File {
	t.Helper()
	f, err := os.Open("testdata/" + name) // `go test` runs in the package dir; the tool ignores testdata/
	if err != nil {
		t.Fatalf("open %s: %v", name, err)
	}
	t.Cleanup(func() { f.Close() })
	return f
}

func TestParseOrders(t *testing.T) {
	orders, err := ParseOrders(openTestdata(t, "orders.csv"))
	if err != nil {
		t.Fatalf("ParseOrders: %v", err)
	}
	want := []Order{{"A1", 1250}, {"A2", 999}, {"A3", 0}}
	if !reflect.DeepEqual(orders, want) {
		t.Fatalf("orders = %v, want %v", orders, want)
	}
	if got := Total(orders); got != 2249 {
		t.Fatalf("Total = %d, want 2249", got)
	}
}

func TestParseOrdersBadAmount(t *testing.T) {
	_, err := ParseOrders(openTestdata(t, "bad_amount.csv"))
	if err == nil {
		t.Fatal("want an error for amount 12.50")
	}
	if !strings.Contains(err.Error(), "line 3") {
		t.Fatalf("err = %q, want it to name line 3", err)
	}
}

// Benchmarks run only with -bench:
//
//	go test -bench=Slugify -benchmem ./...
func BenchmarkSlugify(b *testing.B) {
	for i := 0; i < b.N; i++ {
		Slugify("The Quick Brown Fox: Jumps over 13 lazy dogs!")
	}
}
