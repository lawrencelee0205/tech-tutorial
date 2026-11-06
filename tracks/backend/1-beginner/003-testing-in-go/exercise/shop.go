// Package exercise: small functions that are easy to test well.
// Read shop_test.go first: the tests are the lesson.
package exercise

import (
	"errors"
	"io"
)

// Slugify turns a title into a URL slug. Lowercase ASCII letters and digits are
// kept; every run of anything else becomes a single "-"; no leading or trailing "-".
// Hint: strings.ToLower, a strings.Builder, and a "pending dash" flag.
func Slugify(s string) string {
	// TODO
	return ""
}

var ErrUnknownCurrency = errors.New("unknown currency")

// RateSource is what Convert depends on. In production it calls an FX API;
// in tests it is a fake. Small interface, defined where it is used.
type RateSource interface {
	Rate(currency string) (float64, error)
}

// Convert converts a USD amount in cents to currency, rounded to the nearest cent.
// USD needs no lookup. Lookup errors are wrapped with the currency code.
// Hint: math.Round, fmt.Errorf("convert to %s: %w", ...).
func Convert(src RateSource, usdCents int64, currency string) (int64, error) {
	// TODO
	return 0, nil
}

type Order struct {
	ID          string
	AmountCents int64
}

// ParseOrders reads CSV with a header row "id,amount_cents".
// A non-integer amount is an error that names the line number.
// Hint: csv.NewReader(r).ReadAll(), skip rows[0], strconv.ParseInt.
// The header is line 1, so rows[1:][i] is line i+2.
func ParseOrders(r io.Reader) ([]Order, error) {
	// TODO
	return nil, nil
}

// Total sums the order amounts.
func Total(orders []Order) int64 {
	// TODO
	return 0
}
