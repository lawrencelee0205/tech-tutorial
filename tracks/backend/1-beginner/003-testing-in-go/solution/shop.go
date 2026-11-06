// Package solution: small functions that are easy to test well.
package solution

import (
	"encoding/csv"
	"errors"
	"fmt"
	"io"
	"math"
	"strconv"
	"strings"
)

// Slugify turns a title into a URL slug. Lowercase ASCII letters and digits are
// kept; every run of anything else becomes a single "-"; no leading or trailing "-".
func Slugify(s string) string {
	var b strings.Builder
	pendingDash := false
	for _, r := range strings.ToLower(s) {
		if (r >= 'a' && r <= 'z') || (r >= '0' && r <= '9') {
			if pendingDash && b.Len() > 0 {
				b.WriteByte('-')
			}
			pendingDash = false
			b.WriteRune(r)
			continue
		}
		pendingDash = true
	}
	return b.String()
}

var ErrUnknownCurrency = errors.New("unknown currency")

// RateSource is what Convert depends on. In production it calls an FX API;
// in tests it is a fake. Small interface, defined where it is used.
type RateSource interface {
	Rate(currency string) (float64, error)
}

// Convert converts a USD amount in cents to currency, rounded to the nearest cent.
// USD needs no lookup. Lookup errors are wrapped with the currency code.
func Convert(src RateSource, usdCents int64, currency string) (int64, error) {
	if currency == "USD" {
		return usdCents, nil
	}
	rate, err := src.Rate(currency)
	if err != nil {
		return 0, fmt.Errorf("convert to %s: %w", currency, err)
	}
	return int64(math.Round(float64(usdCents) * rate)), nil
}

type Order struct {
	ID          string
	AmountCents int64
}

// ParseOrders reads CSV with a header row "id,amount_cents".
// A non-integer amount is an error that names the line number.
func ParseOrders(r io.Reader) ([]Order, error) {
	rows, err := csv.NewReader(r).ReadAll()
	if err != nil {
		return nil, fmt.Errorf("read orders: %w", err)
	}
	if len(rows) == 0 {
		return nil, errors.New("read orders: missing header")
	}
	orders := make([]Order, 0, len(rows)-1)
	for i, row := range rows[1:] { // the csv reader guarantees every row has 2 fields
		amount, err := strconv.ParseInt(row[1], 10, 64)
		if err != nil {
			return nil, fmt.Errorf("line %d: amount %q: %w", i+2, row[1], err)
		}
		orders = append(orders, Order{ID: row[0], AmountCents: amount})
	}
	return orders, nil
}

// Total sums the order amounts.
func Total(orders []Order) int64 {
	var sum int64
	for _, o := range orders {
		sum += o.AmountCents
	}
	return sum
}
