package solution

import (
	"crypto/hmac"
	"crypto/sha256"
	"encoding/base64"
	"errors"
	"net/http"
	"net/http/httptest"
	"reflect"
	"strings"
	"testing"
	"time"
)

var (
	testKey = []byte("0123456789abcdef0123456789abcdef") // 32 bytes; real keys come from crypto/rand
	t0      = time.Unix(1767225600, 0)                   // 2026-01-01T00:00:00Z
)

func validClaims() Claims {
	return Claims{
		Subject:   "user-42",
		Issuer:    "https://auth.example.com",
		Audience:  "orders-api",
		IssuedAt:  t0.Unix(),
		NotBefore: t0.Unix(),
		ExpiresAt: t0.Add(15 * time.Minute).Unix(),
		Roles:     []string{"admin"},
	}
}

func verifierAt(now time.Time) *Verifier {
	return &Verifier{
		Key:      testKey,
		Issuer:   "https://auth.example.com",
		Audience: "orders-api",
		Leeway:   30 * time.Second,
		Now:      func() time.Time { return now },
	}
}

func mustSign(t *testing.T, c Claims) string {
	t.Helper()
	tok, err := Sign(c, testKey)
	if err != nil {
		t.Fatalf("Sign: %v", err)
	}
	return tok
}

// handMade builds a token from raw JSON header and payload, signed with HS256
// over whatever header it is given.
func handMade(header, payload string, key []byte) string {
	enc := base64.RawURLEncoding
	in := enc.EncodeToString([]byte(header)) + "." + enc.EncodeToString([]byte(payload))
	h := hmac.New(sha256.New, key)
	h.Write([]byte(in))
	return in + "." + enc.EncodeToString(h.Sum(nil))
}

// Sign is deterministic (same claims, same key, same bytes), so a fixed vector
// pins the exact encoding: base64url, no padding, header {"alg":"HS256","typ":"JWT"}.
// (Cross-checked with: openssl dgst -sha256 -hmac <key> over "header.payload".)
const knownToken = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9" +
	".eyJzdWIiOiJ1c2VyLTQyIiwiaXNzIjoiaHR0cHM6Ly9hdXRoLmV4YW1wbGUuY29tIiwiYXVkIjoib3JkZXJzLWFwaSIsImV4cCI6MTc2NzIyNjUwMCwibmJmIjoxNzY3MjI1NjAwLCJpYXQiOjE3NjcyMjU2MDAsInJvbGVzIjpbImFkbWluIl19" +
	".rdmDvkuG0g_lBSr2GfX5A7hNJKLUYIVjxF2w3dTnmOU"

func TestSignKnownVector(t *testing.T) {
	tok := mustSign(t, validClaims())
	if tok != knownToken {
		t.Fatalf("Sign =\n%s\nwant\n%s", tok, knownToken)
	}
	if strings.ContainsAny(tok, "=+/") {
		t.Fatalf("token %q must be base64url without padding", tok)
	}
	c, err := verifierAt(t0.Add(time.Minute)).Verify(knownToken)
	if err != nil || c.Subject != "user-42" {
		t.Fatalf("Verify(known) = %+v, %v", c, err)
	}
}

func TestRoundTrip(t *testing.T) {
	want := validClaims()
	got, err := verifierAt(t0.Add(time.Minute)).Verify(mustSign(t, want))
	if err != nil {
		t.Fatalf("Verify: %v", err)
	}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("claims = %+v, want %+v", got, want)
	}
}

func TestWeakKey(t *testing.T) {
	if _, err := Sign(validClaims(), []byte("secret")); !errors.Is(err, ErrWeakKey) {
		t.Fatalf("Sign with 6-byte key: err = %v, want ErrWeakKey", err)
	}
}

func TestTamperedPayload(t *testing.T) {
	parts := strings.Split(mustSign(t, validClaims()), ".")
	evil := validClaims()
	evil.Roles = []string{"admin", "superuser"}
	parts[1] = strings.Split(mustSign(t, evil), ".")[1] // swap in another payload, keep the old signature
	_, err := verifierAt(t0.Add(time.Minute)).Verify(strings.Join(parts, "."))
	if !errors.Is(err, ErrBadSignature) {
		t.Fatalf("err = %v, want ErrBadSignature", err)
	}
}

func TestWrongKey(t *testing.T) {
	v := verifierAt(t0.Add(time.Minute))
	v.Key = []byte("ffffffffffffffffffffffffffffffff")
	if _, err := v.Verify(mustSign(t, validClaims())); !errors.Is(err, ErrBadSignature) {
		t.Fatalf("err = %v, want ErrBadSignature", err)
	}
}

// The signature must be checked before the payload is parsed or trusted.
func TestSignatureCheckedBeforePayload(t *testing.T) {
	tok := handMade(`{"alg":"HS256","typ":"JWT"}`, `not json`, []byte("ffffffffffffffffffffffffffffffff"))
	if _, err := verifierAt(t0).Verify(tok); !errors.Is(err, ErrBadSignature) {
		t.Fatalf("garbage payload with a bad signature: err = %v, want ErrBadSignature", err)
	}
	tok = handMade(`{"alg":"HS256","typ":"JWT"}`, `not json`, testKey)
	if _, err := verifierAt(t0).Verify(tok); !errors.Is(err, ErrMalformed) {
		t.Fatalf("garbage payload with a good signature: err = %v, want ErrMalformed", err)
	}
}

func TestAlgPinned(t *testing.T) {
	enc := base64.RawURLEncoding
	payload := `{"sub":"user-42","iss":"https://auth.example.com","aud":"orders-api","exp":1767226500,"roles":["admin"]}`
	cases := map[string]string{
		// The classic: alg none and an empty signature.
		"none": enc.EncodeToString([]byte(`{"alg":"none","typ":"JWT"}`)) + "." + enc.EncodeToString([]byte(payload)) + ".",
		// Algorithm confusion: a header claiming RS256 but HMAC-signed with our key.
		"RS256": handMade(`{"alg":"RS256","typ":"JWT"}`, payload, testKey),
		// Case matters.
		"hs256": handMade(`{"alg":"hs256","typ":"JWT"}`, payload, testKey),
		// No alg at all.
		"missing": handMade(`{"typ":"JWT"}`, payload, testKey),
	}
	for name, tok := range cases {
		t.Run(name, func(t *testing.T) {
			if _, err := verifierAt(t0).Verify(tok); !errors.Is(err, ErrUnsupportedAlg) {
				t.Fatalf("err = %v, want ErrUnsupportedAlg", err)
			}
		})
	}
}

func TestTimeClaims(t *testing.T) {
	tok := mustSign(t, validClaims()) // valid from t0 to t0+15m, leeway 30s
	exp := t0.Add(15 * time.Minute)
	cases := []struct {
		name string
		now  time.Time
		want error
	}{
		{"valid", t0.Add(time.Minute), nil},
		{"just expired, within leeway", exp.Add(10 * time.Second), nil},
		{"expired beyond leeway", exp.Add(31 * time.Second), ErrExpired},
		{"nbf in future, within leeway", t0.Add(-10 * time.Second), nil},
		{"nbf in future beyond leeway", t0.Add(-time.Minute), ErrNotYetValid},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			_, err := verifierAt(tc.now).Verify(tok)
			if !errors.Is(err, tc.want) {
				t.Fatalf("err = %v, want %v", err, tc.want)
			}
		})
	}
}

func TestMissingExpRejected(t *testing.T) {
	c := validClaims()
	c.ExpiresAt = 0
	if _, err := verifierAt(t0).Verify(mustSign(t, c)); !errors.Is(err, ErrExpired) {
		t.Fatalf("token without exp: err = %v, want ErrExpired", err)
	}
}

func TestIssuerAndAudience(t *testing.T) {
	c := validClaims()
	c.Audience = "billing-api"
	if _, err := verifierAt(t0).Verify(mustSign(t, c)); !errors.Is(err, ErrWrongAudience) {
		t.Fatalf("aud mismatch: err = %v, want ErrWrongAudience", err)
	}
	c = validClaims()
	c.Issuer = "https://evil.example.com"
	if _, err := verifierAt(t0).Verify(mustSign(t, c)); !errors.Is(err, ErrWrongIssuer) {
		t.Fatalf("iss mismatch: err = %v, want ErrWrongIssuer", err)
	}
}

func TestMalformed(t *testing.T) {
	good := strings.Split(mustSign(t, validClaims()), ".")
	cases := map[string]string{
		"empty":          "",
		"two segments":   good[0] + "." + good[1],
		"four segments":  strings.Join(good, ".") + ".x",
		"bad base64 hdr": "!!!." + good[1] + "." + good[2],
		"bad base64 sig": good[0] + "." + good[1] + ".***",
		"padded sig":     good[0] + "." + good[1] + "." + good[2] + "=",
		"header not json": base64.RawURLEncoding.EncodeToString([]byte("hello")) +
			"." + good[1] + "." + good[2],
	}
	for name, tok := range cases {
		t.Run(name, func(t *testing.T) {
			_, err := verifierAt(t0).Verify(tok) // must not panic
			if !errors.Is(err, ErrMalformed) {
				t.Fatalf("err = %v, want ErrMalformed", err)
			}
		})
	}
}

func TestBearerMiddleware(t *testing.T) {
	var got Claims
	var called bool
	h := Bearer(verifierAt(t0.Add(time.Minute)))(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		called = true
		var ok bool
		got, ok = ClaimsFrom(r.Context())
		if !ok {
			t.Error("no claims in context")
		}
	}))
	tok := mustSign(t, validClaims())

	cases := []struct {
		name, auth string
		want       int
	}{
		{"no header", "", http.StatusUnauthorized},
		{"wrong scheme", "Basic dXNlcjpwYXNz", http.StatusUnauthorized},
		{"bad token", "Bearer " + tok + "x", http.StatusUnauthorized},
		{"valid", "Bearer " + tok, http.StatusOK},
		{"scheme is case-insensitive", "bearer " + tok, http.StatusOK},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			called, got = false, Claims{}
			req := httptest.NewRequest("GET", "/orders", nil)
			if tc.auth != "" {
				req.Header.Set("Authorization", tc.auth)
			}
			rec := httptest.NewRecorder()
			h.ServeHTTP(rec, req)
			if rec.Code != tc.want {
				t.Fatalf("status = %d, want %d", rec.Code, tc.want)
			}
			if tc.want == http.StatusUnauthorized {
				if called {
					t.Fatal("next handler ran for an unauthenticated request")
				}
				if !strings.HasPrefix(rec.Header().Get("WWW-Authenticate"), "Bearer") {
					t.Fatalf("WWW-Authenticate = %q, want it to start with Bearer", rec.Header().Get("WWW-Authenticate"))
				}
				return
			}
			if got.Subject != "user-42" || !reflect.DeepEqual(got.Roles, []string{"admin"}) {
				t.Fatalf("claims in context = %+v", got)
			}
		})
	}
}

func TestClaimsFromEmptyContext(t *testing.T) {
	if _, ok := ClaimsFrom(httptest.NewRequest("GET", "/", nil).Context()); ok {
		t.Fatal("ClaimsFrom on a bare context must return ok=false")
	}
}
