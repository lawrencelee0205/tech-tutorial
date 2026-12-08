// Package exercise: the client side of OAuth 2.0 / OpenID Connect login with the
// authorization code flow and PKCE.
package exercise

import (
	"context"
	"crypto/rand"
	"encoding/base64"
	"errors"
	"fmt"
	"net/http"
)

// loginCookie holds "state.verifier.nonce" between Login and Callback.
const loginCookie = "oauth_login"

// TokenResponse is the JSON body of a successful token endpoint response
// (RFC 6749 section 5.1). IDToken is only present for OpenID Connect logins.
type TokenResponse struct {
	AccessToken  string `json:"access_token"`
	TokenType    string `json:"token_type"`
	ExpiresIn    int    `json:"expires_in"`
	RefreshToken string `json:"refresh_token,omitempty"`
	IDToken      string `json:"id_token,omitempty"`
	Scope        string `json:"scope,omitempty"`
}

// TokenError is an error response from the token endpoint (RFC 6749 section 5.2),
// for example {"error":"invalid_grant"}.
type TokenError struct {
	Status      int    // HTTP status code
	Code        string // the "error" field
	Description string // the "error_description" field
}

func (e *TokenError) Error() string {
	return fmt.Sprintf("token endpoint: %d %s: %s", e.Status, e.Code, e.Description)
}

// Client is an OAuth 2.0 client registered with one authorization server.
type Client struct {
	ClientID     string
	ClientSecret string // empty for a public client (SPA, mobile app)
	AuthURL      string // authorization endpoint, e.g. https://idp.example/authorize
	TokenURL     string // token endpoint, e.g. https://idp.example/token
	RedirectURL  string // must exactly match a redirect URI registered with the provider
	Scopes       []string
	HTTP         *http.Client // nil means a client with a 10 s timeout

	// OnLogin is called by Callback after a successful code exchange. nonce is the
	// value sent in the authorization request; compare it with the ID token's
	// nonce claim. This is where the app validates the ID token and creates its
	// own session (lesson 014).
	OnLogin func(w http.ResponseWriter, r *http.Request, tok *TokenResponse, nonce string)
}

// randomToken returns n random bytes, base64url-encoded without padding.
// Use it for state, nonce and the PKCE verifier.
func randomToken(n int) (string, error) {
	b := make([]byte, n)
	if _, err := rand.Read(b); err != nil {
		return "", err
	}
	return base64.RawURLEncoding.EncodeToString(b), nil
}

// Challenge returns the S256 PKCE code challenge for verifier:
// BASE64URL(SHA256(verifier)) without padding (RFC 7636 section 4.2).
// Hint: sha256.Sum256, then base64.RawURLEncoding on sum[:].
func Challenge(verifier string) string {
	// TODO
	return ""
}

// NewPKCE returns a fresh code verifier (43 characters from 32 random bytes) and
// its S256 code challenge.
// Hint: randomToken(32) already gives 43 characters from the allowed charset.
func NewPKCE() (verifier, challenge string, err error) {
	// TODO
	return "", "", nil
}

// AuthCodeURL builds the authorization request URL the browser is redirected to.
// Any query parameters already on AuthURL are kept. nonce is omitted when empty.
// Parameters: response_type=code, client_id, redirect_uri, scope (space-separated),
// state, code_challenge, code_challenge_method=S256, nonce.
// Hint: url.Parse(c.AuthURL), q := u.Query(), q.Set(...), u.RawQuery = q.Encode().
// Never build the query with string concatenation: values must be URL-encoded.
func (c *Client) AuthCodeURL(state, challenge, nonce string) string {
	// TODO
	return c.AuthURL
}

// Login starts a login: it creates state, a PKCE verifier and a nonce, stores
// them in a short-lived HttpOnly cookie, and redirects (302) to the provider.
// Hint: cookie loginCookie with Value state+"."+verifier+"."+nonce, Path "/",
// MaxAge 600, HttpOnly, Secure, SameSite Lax (Strict would drop it on the
// cross-site redirect back from the provider). Then http.Redirect(..., http.StatusFound).
func (c *Client) Login(w http.ResponseWriter, r *http.Request) {
	// TODO
	http.Error(w, "not implemented", http.StatusNotImplemented)
}

// Callback handles the provider's redirect back to RedirectURL. It checks state
// against the login cookie (400 if missing or different), answers 403 for
// error=access_denied, exchanges the code (502 on failure) and calls OnLogin.
// Hint, in this order:
//  1. r.Cookie(loginCookie), strings.Split on ".", compare parts[0] with the
//     state query parameter using crypto/subtle.ConstantTimeCompare. 400 if not equal.
//  2. Delete the cookie (same name and Path, MaxAge -1).
//  3. error=access_denied -> 403; any other error -> 502; no code -> 400.
//  4. c.Exchange(r.Context(), code, verifier); error -> 502.
//  5. c.OnLogin(w, r, tok, nonce) if set, otherwise write "logged in".
func (c *Client) Callback(w http.ResponseWriter, r *http.Request) {
	// TODO
	http.Error(w, "not implemented", http.StatusNotImplemented)
}

// Exchange trades an authorization code for tokens at TokenURL (RFC 6749
// section 4.1.3 plus the PKCE code_verifier). A confidential client
// authenticates with HTTP Basic; a public client sends only client_id.
// Hint:
//   - form := url.Values{"grant_type": {"authorization_code"}, "code": ..., "redirect_uri": ..., "code_verifier": ...}
//   - http.NewRequestWithContext(ctx, "POST", c.TokenURL, strings.NewReader(form.Encode()))
//   - Content-Type: application/x-www-form-urlencoded; Accept: application/json
//   - req.SetBasicAuth(url.QueryEscape(id), url.QueryEscape(secret)) if ClientSecret != ""
//   - status != 200: decode {"error","error_description"} into a *TokenError
//   - status 200: decode into TokenResponse; an empty access_token is an error
//   - read at most 1 MiB of body (io.LimitReader)
func (c *Client) Exchange(ctx context.Context, code, verifier string) (*TokenResponse, error) {
	// TODO
	return nil, errors.New("not implemented")
}
