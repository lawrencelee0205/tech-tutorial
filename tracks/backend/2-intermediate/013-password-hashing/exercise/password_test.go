package exercise

import (
	"encoding/base64"
	"errors"
	"strings"
	"testing"
	"time"
)

// Real deployments use ~600_000 iterations. Tests use far fewer to stay fast.
var testParams = Params{Iterations: 1_000}

func mustHash(t *testing.T, password string, p Params) string {
	t.Helper()
	h, err := Hash(password, p)
	if err != nil {
		t.Fatalf("Hash: %v", err)
	}
	return h
}

func TestEncodedFormat(t *testing.T) {
	h := mustHash(t, "hunter2", testParams)
	parts := strings.Split(h, "$")
	if len(parts) != 5 || parts[0] != "" {
		t.Fatalf("Hash = %q, want $pbkdf2-sha256$i=<n>$<salt>$<key>", h)
	}
	if parts[1] != "pbkdf2-sha256" || parts[2] != "i=1000" {
		t.Fatalf("Hash = %q, want algorithm pbkdf2-sha256 and i=1000", h)
	}
	salt, err := base64.RawStdEncoding.DecodeString(parts[3])
	if err != nil || len(salt) != 16 {
		t.Fatalf("salt %q: %d bytes, err %v; want 16 bytes of unpadded base64", parts[3], len(salt), err)
	}
	key, err := base64.RawStdEncoding.DecodeString(parts[4])
	if err != nil || len(key) != 32 {
		t.Fatalf("key %q: %d bytes, err %v; want 32 bytes of unpadded base64", parts[4], len(key), err)
	}
}

func TestHashRejectsBadParams(t *testing.T) {
	if _, err := Hash("pw", Params{Iterations: 0}); err == nil {
		t.Fatal("Hash with 0 iterations: want an error")
	}
}

func TestRoundTrip(t *testing.T) {
	h := mustHash(t, "correct horse battery staple", testParams)
	ok, needsRehash, err := Verify("correct horse battery staple", h, testParams)
	if err != nil || !ok || needsRehash {
		t.Fatalf("Verify(right password) = %v, %v, %v; want true, false, nil", ok, needsRehash, err)
	}
}

func TestWrongPassword(t *testing.T) {
	h := mustHash(t, "hunter2", testParams)
	for _, pw := range []string{"hunter3", "Hunter2", "", "hunter2 "} {
		ok, needsRehash, err := Verify(pw, h, testParams)
		if err != nil || ok || needsRehash {
			t.Errorf("Verify(%q) = %v, %v, %v; want false, false, nil", pw, ok, needsRehash, err)
		}
	}
}

func TestSaltMakesHashesDiffer(t *testing.T) {
	a := mustHash(t, "same password", testParams)
	b := mustHash(t, "same password", testParams)
	if a == b {
		t.Fatalf("two hashes of the same password are identical (%q): is the salt random?", a)
	}
	for _, h := range []string{a, b} {
		if ok, _, _ := Verify("same password", h, testParams); !ok {
			t.Fatalf("Verify(%q) = false, want true", h)
		}
	}
}

func TestMalformed(t *testing.T) {
	good := mustHash(t, "pw", testParams)
	parts := strings.Split(good, "$")
	salt, key := parts[3], parts[4]

	cases := map[string]string{
		"empty":            "",
		"plain text":       "pw",
		"other algorithm":  "$bcrypt$i=1000$" + salt + "$" + key,
		"missing i=":       "$pbkdf2-sha256$1000$" + salt + "$" + key,
		"non-numeric iter": "$pbkdf2-sha256$i=abc$" + salt + "$" + key,
		"zero iter":        "$pbkdf2-sha256$i=0$" + salt + "$" + key,
		"negative iter":    "$pbkdf2-sha256$i=-5$" + salt + "$" + key,
		"huge iter":        "$pbkdf2-sha256$i=999999999999$" + salt + "$" + key,
		"bad salt base64":  "$pbkdf2-sha256$i=1000$!!!$" + key,
		"empty salt":       "$pbkdf2-sha256$i=1000$$" + key,
		"bad key base64":   "$pbkdf2-sha256$i=1000$" + salt + "$***",
		"empty key":        "$pbkdf2-sha256$i=1000$" + salt + "$",
		"missing key":      "$pbkdf2-sha256$i=1000$" + salt,
		"extra field":      good + "$extra",
		"no leading $":     strings.TrimPrefix(good, "$"),
	}
	for name, enc := range cases {
		t.Run(name, func(t *testing.T) {
			ok, needsRehash, err := Verify("pw", enc, testParams)
			if !errors.Is(err, ErrMalformedHash) || ok || needsRehash {
				t.Fatalf("Verify(%q) = %v, %v, %v; want false, false, ErrMalformedHash", enc, ok, needsRehash, err)
			}
		})
	}
}

func TestTamperedKey(t *testing.T) {
	h := mustHash(t, "pw", testParams)
	// Swap the first base64 character of the key for another valid one.
	i := strings.LastIndex(h, "$") + 1
	repl := "A"
	if h[i] == 'A' {
		repl = "B"
	}
	tampered := h[:i] + repl + h[i+1:]
	if ok, _, err := Verify("pw", tampered, testParams); ok {
		t.Fatalf("Verify(tampered) = true (err %v), want false", err)
	}
}

func TestNeedsRehash(t *testing.T) {
	old := mustHash(t, "pw", Params{Iterations: 500})
	ok, needsRehash, err := Verify("pw", old, testParams)
	if err != nil || !ok || !needsRehash {
		t.Fatalf("Verify(old hash, stronger params) = %v, %v, %v; want true, true, nil", ok, needsRehash, err)
	}
	ok, needsRehash, _ = Verify("wrong", old, testParams)
	if ok || needsRehash {
		t.Fatalf("Verify(wrong password, old hash) = %v, %v; want false, false (never rehash on failure)", ok, needsRehash)
	}
}

func TestLogin(t *testing.T) {
	users := map[string]string{
		"alice": mustHash(t, "alice-pw", testParams),
		"bob":   mustHash(t, "bob-pw", Params{Iterations: 500}),
	}
	if err := Login(users, "alice", "alice-pw", testParams); err != nil {
		t.Fatalf("Login(alice, right password) = %v, want nil", err)
	}
	if err := Login(users, "alice", "nope", testParams); !errors.Is(err, ErrInvalidCredentials) {
		t.Fatalf("Login(alice, wrong password) = %v, want ErrInvalidCredentials", err)
	}
	if err := Login(users, "mallory", "whatever", testParams); !errors.Is(err, ErrInvalidCredentials) {
		t.Fatalf("Login(unknown user) = %v, want ErrInvalidCredentials (same as a wrong password)", err)
	}

	oldBob := users["bob"]
	if err := Login(users, "bob", "bob-pw", testParams); err != nil {
		t.Fatalf("Login(bob) = %v, want nil", err)
	}
	if users["bob"] == oldBob || !strings.Contains(users["bob"], "$i=1000$") {
		t.Fatalf("bob's hash after login = %q, want it upgraded to i=1000", users["bob"])
	}
	if ok, needsRehash, _ := Verify("bob-pw", users["bob"], testParams); !ok || needsRehash {
		t.Fatal("bob's upgraded hash should verify and not need another rehash")
	}
}

// An unknown username must cost about as much as a wrong password, or response
// times reveal which accounts exist.
func TestLoginUnknownUserTiming(t *testing.T) {
	p := Params{Iterations: 5_000}
	users := map[string]string{"alice": mustHash(t, "alice-pw", p)}

	timeIt := func(user string) time.Duration {
		best := time.Duration(1<<63 - 1)
		for range 3 {
			start := time.Now()
			_ = Login(users, user, "wrong", p)
			best = min(best, time.Since(start))
		}
		return best
	}
	known, unknown := timeIt("alice"), timeIt("mallory")
	if unknown < known/4 {
		t.Fatalf("unknown user took %v, wrong password took %v: run the KDF for unknown users too", unknown, known)
	}
}
