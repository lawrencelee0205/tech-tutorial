// Package solution: storing and checking passwords with a slow, salted KDF.
//
// Production code would use golang.org/x/crypto/argon2 (or bcrypt). This lesson
// uses stdlib crypto/pbkdf2 (Go 1.24+) so the track stays stdlib-only; the
// encoding, salting, rehash and comparison logic is the same either way.
package solution

import (
	"crypto/pbkdf2"
	"crypto/rand"
	"crypto/sha256"
	"crypto/subtle"
	"encoding/base64"
	"errors"
	"fmt"
	"strconv"
	"strings"
)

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
func Hash(password string, p Params) (string, error) {
	if p.Iterations < 1 || p.Iterations > maxIterations {
		return "", fmt.Errorf("iterations %d out of range", p.Iterations)
	}
	salt := make([]byte, saltLen)
	if _, err := rand.Read(salt); err != nil {
		return "", err
	}
	key, err := pbkdf2.Key(sha256.New, password, salt, p.Iterations, keyLen)
	if err != nil {
		return "", err
	}
	return fmt.Sprintf("$%s$i=%d$%s$%s", algorithm, p.Iterations,
		base64.RawStdEncoding.EncodeToString(salt),
		base64.RawStdEncoding.EncodeToString(key)), nil
}

// decoded is a parsed encoded hash.
type decoded struct {
	iterations int
	salt, key  []byte
}

func parse(encoded string) (decoded, error) {
	// "$a$b$c$d" splits into ["", a, b, c, d].
	parts := strings.Split(encoded, "$")
	if len(parts) != 5 || parts[0] != "" || parts[1] != algorithm {
		return decoded{}, ErrMalformedHash
	}
	n, ok := strings.CutPrefix(parts[2], "i=")
	if !ok {
		return decoded{}, ErrMalformedHash
	}
	iter, err := strconv.Atoi(n)
	if err != nil || iter < 1 || iter > maxIterations {
		return decoded{}, ErrMalformedHash
	}
	salt, err := base64.RawStdEncoding.DecodeString(parts[3])
	if err != nil || len(salt) == 0 {
		return decoded{}, ErrMalformedHash
	}
	key, err := base64.RawStdEncoding.DecodeString(parts[4])
	if err != nil || len(key) == 0 {
		return decoded{}, ErrMalformedHash
	}
	return decoded{iterations: iter, salt: salt, key: key}, nil
}

// Verify reports whether password matches encoded. needsRehash is true when the
// password matched but encoded was made with weaker settings than current, so
// the caller should store a fresh Hash(password, current). A malformed encoded
// string returns ErrMalformedHash; a wrong password is not an error.
func Verify(password, encoded string, current Params) (ok, needsRehash bool, err error) {
	d, err := parse(encoded)
	if err != nil {
		return false, false, err
	}
	// Re-derive with the stored salt and cost, and the stored key's length.
	got, err := pbkdf2.Key(sha256.New, password, d.salt, d.iterations, len(d.key))
	if err != nil {
		return false, false, err
	}
	// Constant time: a byte-by-byte == can leak how many leading bytes matched.
	if subtle.ConstantTimeCompare(got, d.key) != 1 {
		return false, false, nil
	}
	return true, d.iterations < current.Iterations, nil
}

// Login checks username and password against users (username -> encoded hash).
// Every failure returns ErrInvalidCredentials. For an unknown username it still
// runs the KDF once, so the response takes about as long as a wrong password and
// timing doesn't reveal which usernames exist. On success with outdated params,
// it stores the upgraded hash in users.
func Login(users map[string]string, username, password string, p Params) error {
	encoded, found := users[username]
	if !found {
		_, _ = Hash(password, p) // dummy work, result discarded
		return ErrInvalidCredentials
	}
	ok, needsRehash, err := Verify(password, encoded, p)
	if err != nil || !ok {
		return ErrInvalidCredentials
	}
	if needsRehash {
		if h, err := Hash(password, p); err == nil {
			users[username] = h
		}
	}
	return nil
}
