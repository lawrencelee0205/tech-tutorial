// Package solution: a hand-rolled HS256 JWT signer, verifier and bearer-token
// middleware, written to understand the format. Use a vetted library in production.
package solution

import (
	"context"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"strings"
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

// headerHS256 is the only header this package produces. Fixed bytes make Sign
// deterministic, which the known-vector test relies on.
const headerHS256 = `{"alg":"HS256","typ":"JWT"}`

var b64 = base64.RawURLEncoding // base64url, no padding

// mac returns HMAC-SHA256(key, signingInput).
func mac(key []byte, signingInput string) []byte {
	h := hmac.New(sha256.New, key)
	h.Write([]byte(signingInput))
	return h.Sum(nil)
}

// Sign returns header.payload.signature, each part base64url without padding,
// with the signature computed as HMAC-SHA256 over "header.payload".
func Sign(c Claims, key []byte) (string, error) {
	if len(key) < MinKeyLen {
		return "", ErrWeakKey
	}
	payload, err := json.Marshal(c)
	if err != nil {
		return "", err
	}
	signingInput := b64.EncodeToString([]byte(headerHS256)) + "." + b64.EncodeToString(payload)
	return signingInput + "." + b64.EncodeToString(mac(key, signingInput)), nil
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

// Verify checks, in this order: shape, header (alg pinned to HS256), signature,
// then the claims. Nothing from the payload is trusted before the signature is.
func (v *Verifier) Verify(token string) (Claims, error) {
	if len(v.Key) < MinKeyLen {
		return Claims{}, ErrWeakKey
	}
	parts := strings.Split(token, ".")
	if len(parts) != 3 {
		return Claims{}, ErrMalformed
	}

	// 1. Header: the server decides the algorithm; the header only has to agree.
	rawHeader, err := b64.DecodeString(parts[0])
	if err != nil {
		return Claims{}, ErrMalformed
	}
	var header struct {
		Alg string `json:"alg"`
		Typ string `json:"typ"`
	}
	if err := json.Unmarshal(rawHeader, &header); err != nil {
		return Claims{}, ErrMalformed
	}
	if header.Alg != "HS256" {
		return Claims{}, fmt.Errorf("%w: %q", ErrUnsupportedAlg, header.Alg)
	}
	if header.Typ != "" && header.Typ != "JWT" {
		return Claims{}, ErrMalformed
	}

	// 2. Signature, compared in constant time.
	sig, err := b64.DecodeString(parts[2])
	if err != nil {
		return Claims{}, ErrMalformed
	}
	if !hmac.Equal(sig, mac(v.Key, parts[0]+"."+parts[1])) {
		return Claims{}, ErrBadSignature
	}

	// 3. Only now decode the payload.
	rawPayload, err := b64.DecodeString(parts[1])
	if err != nil {
		return Claims{}, ErrMalformed
	}
	var c Claims
	if err := json.Unmarshal(rawPayload, &c); err != nil {
		return Claims{}, ErrMalformed
	}

	// 4. Claims.
	now := time.Now()
	if v.Now != nil {
		now = v.Now()
	}
	if c.ExpiresAt == 0 {
		return Claims{}, fmt.Errorf("%w: no exp claim", ErrExpired)
	}
	if !now.Before(time.Unix(c.ExpiresAt, 0).Add(v.Leeway)) {
		return Claims{}, ErrExpired
	}
	if c.NotBefore != 0 && now.Before(time.Unix(c.NotBefore, 0).Add(-v.Leeway)) {
		return Claims{}, ErrNotYetValid
	}
	if v.Issuer != "" && c.Issuer != v.Issuer {
		return Claims{}, ErrWrongIssuer
	}
	if v.Audience != "" && c.Audience != v.Audience {
		return Claims{}, ErrWrongAudience
	}
	return c, nil
}

type claimsKey struct{}

// ClaimsFrom returns the claims stored by the Bearer middleware.
func ClaimsFrom(ctx context.Context) (Claims, bool) {
	c, ok := ctx.Value(claimsKey{}).(Claims)
	return c, ok
}

// Bearer requires "Authorization: Bearer <token>" with a token v accepts. On
// success the claims go into the request context; otherwise it answers 401 with
// a WWW-Authenticate header and does not call next.
func Bearer(v *Verifier) func(http.Handler) http.Handler {
	return func(next http.Handler) http.Handler {
		return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			scheme, token, ok := strings.Cut(r.Header.Get("Authorization"), " ")
			if !ok || !strings.EqualFold(scheme, "Bearer") || token == "" {
				w.Header().Set("WWW-Authenticate", `Bearer realm="api"`)
				http.Error(w, "unauthorized", http.StatusUnauthorized)
				return
			}
			c, err := v.Verify(token)
			if err != nil {
				// Don't tell the client which check failed; log err server-side if needed.
				w.Header().Set("WWW-Authenticate", `Bearer realm="api", error="invalid_token"`)
				http.Error(w, "unauthorized", http.StatusUnauthorized)
				return
			}
			next.ServeHTTP(w, r.WithContext(context.WithValue(r.Context(), claimsKey{}, c)))
		})
	}
}
