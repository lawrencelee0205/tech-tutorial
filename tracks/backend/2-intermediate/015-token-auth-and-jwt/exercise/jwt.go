// Package exercise: a hand-rolled HS256 JWT signer, verifier and bearer-token
// middleware, written to understand the format. Use a vetted library in production.
package exercise

import (
	"context"
	"encoding/base64"
	"errors"
	"net/http"
	"time"
)

// Claims is the JWT payload: registered claims plus one private claim (roles).
// It is signed, not encrypted: anyone holding the token can read it.
type Claims struct {
	Subject   string   `json:"sub,omitempty"`
	Issuer    string   `json:"iss,omitempty"`
	Audience  string   `json:"aud,omitempty"`
	ExpiresAt int64    `json:"exp,omitempty"` // Unix seconds
	NotBefore int64    `json:"nbf,omitempty"` // Unix seconds
	IssuedAt  int64    `json:"iat,omitempty"` // Unix seconds
	ID        string   `json:"jti,omitempty"`
	Roles     []string `json:"roles,omitempty"`
}

var (
	ErrMalformed      = errors.New("jwt: malformed token")
	ErrBadSignature   = errors.New("jwt: bad signature")
	ErrUnsupportedAlg = errors.New("jwt: unsupported algorithm")
	ErrExpired        = errors.New("jwt: token expired")
	ErrNotYetValid    = errors.New("jwt: token not valid yet")
	ErrWrongAudience  = errors.New("jwt: wrong audience")
	ErrWrongIssuer    = errors.New("jwt: wrong issuer")
	ErrWeakKey        = errors.New("jwt: HMAC key shorter than 32 bytes")
)

// MinKeyLen is the minimum HS256 key length: as many bytes as the SHA-256 output.
const MinKeyLen = 32

// headerHS256 is the only header this package produces. Use these exact bytes:
// the known-vector test depends on them.
const headerHS256 = `{"alg":"HS256","typ":"JWT"}`

var b64 = base64.RawURLEncoding // base64url, no padding

// errTODO makes the stubs compile while failing the tests.
var errTODO = errors.New("TODO: not implemented")

// Sign returns header.payload.signature, each part base64url without padding,
// with the signature computed as HMAC-SHA256 over "header.payload".
// Keys shorter than MinKeyLen return ErrWeakKey.
// Hint: json.Marshal(c); signingInput := b64.EncodeToString(header) + "." + b64.EncodeToString(payload);
// h := hmac.New(sha256.New, key); h.Write([]byte(signingInput)); h.Sum(nil).
func Sign(c Claims, key []byte) (string, error) {
	// TODO
	return "", errTODO
}

// Verifier checks HS256 tokens. Issuer and Audience are checked when non-empty.
// Leeway tolerates clock skew between the issuer and this server.
type Verifier struct {
	Key      []byte
	Issuer   string
	Audience string
	Leeway   time.Duration
	Now      func() time.Time // nil means time.Now
}

// Verify checks, in this order:
//  1. Key at least MinKeyLen bytes, else ErrWeakKey.
//  2. Exactly 3 dot-separated segments, else ErrMalformed (strings.Split).
//  3. Header decodes (b64, then JSON into struct{Alg, Typ string}) else ErrMalformed;
//     Alg must be exactly "HS256" else ErrUnsupportedAlg; Typ must be "" or "JWT".
//  4. Signature decodes, and hmac.Equal(sig, HMAC(key, parts[0]+"."+parts[1])),
//     else ErrBadSignature. Do NOT look at the payload before this step.
//  5. Payload decodes into Claims, else ErrMalformed.
//  6. exp is required: now must be before exp+Leeway, else ErrExpired.
//     If nbf is set: now must not be before nbf-Leeway, else ErrNotYetValid.
//     Then iss (ErrWrongIssuer) and aud (ErrWrongAudience) when configured.
//
// Hint: time.Unix(c.ExpiresAt, 0).Add(v.Leeway); wrap with fmt.Errorf("%w: ...", Err...)
// if you want more detail, the tests use errors.Is.
func (v *Verifier) Verify(token string) (Claims, error) {
	// TODO
	return Claims{}, errTODO
}

type claimsKey struct{}

// ClaimsFrom returns the claims stored by the Bearer middleware.
// Hint: comma-ok type assertion on ctx.Value(claimsKey{}).
func ClaimsFrom(ctx context.Context) (Claims, bool) {
	// TODO
	return Claims{}, false
}

// Bearer requires "Authorization: Bearer <token>" (scheme case-insensitive) with a
// token v accepts. On success the claims go into the request context; otherwise it
// sets a WWW-Authenticate header starting with "Bearer", answers 401 and does not
// call next.
// Hint: strings.Cut(header, " "), strings.EqualFold(scheme, "Bearer"),
// context.WithValue(r.Context(), claimsKey{}, c), and don't forget to return.
func Bearer(v *Verifier) func(http.Handler) http.Handler {
	// TODO
	return func(next http.Handler) http.Handler { return next }
}
