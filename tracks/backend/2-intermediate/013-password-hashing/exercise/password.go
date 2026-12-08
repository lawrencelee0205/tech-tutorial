// Package exercise: storing and checking passwords with a slow, salted KDF.
//
// Production code would use golang.org/x/crypto/argon2 (or bcrypt). This lesson
// uses stdlib crypto/pbkdf2 (Go 1.24+) so the track stays stdlib-only; the
// encoding, salting, rehash and comparison logic is the same either way.
package exercise

import (
	"errors"
)

// Useful imports for the solution: crypto/pbkdf2, crypto/rand, crypto/sha256,
// crypto/subtle, encoding/base64, fmt, strconv, strings.

const (
	algorithm = "pbkdf2-sha256"
	saltLen   = 16
	keyLen    = 32

	// maxIterations stops a tampered or corrupt hash from making one login
	// burn minutes of CPU.
	maxIterations = 10_000_000
)

// ErrMalformedHash means an encoded hash string could not be parsed.
var ErrMalformedHash = errors.New("malformed password hash")

// ErrInvalidCredentials is the only error Login returns for a bad username or
// password, so callers can't tell which one was wrong.
var ErrInvalidCredentials = errors.New("invalid credentials")

// Params are the cost settings for new hashes. OWASP (2023+) recommends
// 600_000 iterations for PBKDF2-HMAC-SHA256.
type Params struct {
	Iterations int
}

// Hash derives a key from password with a fresh 16-byte random salt and returns
// it in PHC-style form:
//
//	$pbkdf2-sha256$i=<iterations>$<salt>$<key>
//
// salt and key are unpadded standard base64 (base64.RawStdEncoding).
// Hint: reject Iterations outside 1..maxIterations; salt from rand.Read;
// key, err := pbkdf2.Key(sha256.New, password, salt, p.Iterations, keyLen).
func Hash(password string, p Params) (string, error) {
	// TODO
	return "", errors.New("not implemented")
}

// Verify reports whether password matches encoded. needsRehash is true when the
// password matched but encoded was made with weaker settings than current, so
// the caller should store a fresh Hash(password, current). A malformed encoded
// string returns ErrMalformedHash; a wrong password is not an error.
// Hint: strings.Split(encoded, "$") gives ["", alg, "i=N", salt, key]. Check
// every part (count, algorithm, strings.CutPrefix + strconv.Atoi, range, base64,
// non-empty) before using it. Re-derive with the stored salt, iterations and
// len(key), then compare with subtle.ConstantTimeCompare, never ==.
func Verify(password, encoded string, current Params) (ok, needsRehash bool, err error) {
	// TODO
	return false, false, nil
}

// Login checks username and password against users (username -> encoded hash).
// Every failure returns ErrInvalidCredentials. For an unknown username it still
// runs the KDF once, so the response takes about as long as a wrong password and
// timing doesn't reveal which usernames exist. On success with outdated params,
// it stores the upgraded hash in users.
// Hint: for an unknown user, _, _ = Hash(password, p) and discard the result.
// Map a malformed hash to ErrInvalidCredentials too.
func Login(users map[string]string, username, password string, p Params) error {
	// TODO
	return nil
}
