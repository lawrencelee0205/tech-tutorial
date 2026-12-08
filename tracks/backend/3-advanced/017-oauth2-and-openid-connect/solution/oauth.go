// Package solution: the client side of OAuth 2.0 / OpenID Connect login with the
// authorization code flow and PKCE.
package solution

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"crypto/subtle"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strings"
	"time"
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
func randomToken(n int) (string, error) {
	b := make([]byte, n)
	if _, err := rand.Read(b); err != nil {
		return "", err
	}
	return base64.RawURLEncoding.EncodeToString(b), nil
}

// Challenge returns the S256 PKCE code challenge for verifier:
// BASE64URL(SHA256(verifier)) without padding (RFC 7636 section 4.2).
func Challenge(verifier string) string {
	sum := sha256.Sum256([]byte(verifier))
	return base64.RawURLEncoding.EncodeToString(sum[:])
}

// NewPKCE returns a fresh code verifier (43 characters from 32 random bytes) and
// its S256 code challenge.
func NewPKCE() (verifier, challenge string, err error) {
	verifier, err = randomToken(32)
	if err != nil {
		return "", "", err
	}
	return verifier, Challenge(verifier), nil
}

// AuthCodeURL builds the authorization request URL the browser is redirected to.
// Any query parameters already on AuthURL are kept. nonce is omitted when empty.
func (c *Client) AuthCodeURL(state, challenge, nonce string) string {
	u, err := url.Parse(c.AuthURL)
	if err != nil {
		return ""
	}
	q := u.Query()
	q.Set("response_type", "code")
	q.Set("client_id", c.ClientID)
	q.Set("redirect_uri", c.RedirectURL)
	q.Set("scope", strings.Join(c.Scopes, " "))
	q.Set("state", state)
	q.Set("code_challenge", challenge)
	q.Set("code_challenge_method", "S256")
	if nonce != "" {
		q.Set("nonce", nonce)
	}
	u.RawQuery = q.Encode()
	return u.String()
}

// Login starts a login: it creates state, a PKCE verifier and a nonce, stores
// them in a short-lived HttpOnly cookie, and redirects (302) to the provider.
func (c *Client) Login(w http.ResponseWriter, r *http.Request) {
	state, err1 := randomToken(32)
	nonce, err2 := randomToken(32)
	verifier, challenge, err3 := NewPKCE()
	if err := errors.Join(err1, err2, err3); err != nil {
		http.Error(w, "internal server error", http.StatusInternalServerError)
		return
	}
	http.SetCookie(w, &http.Cookie{
		Name:     loginCookie,
		Value:    state + "." + verifier + "." + nonce, // base64url never contains "."
		Path:     "/",
		MaxAge:   600, // the user has 10 minutes to finish logging in
		HttpOnly: true,
		Secure:   true,
		SameSite: http.SameSiteLaxMode, // Lax, not Strict: the callback is a cross-site redirect
	})
	http.Redirect(w, r, c.AuthCodeURL(state, challenge, nonce), http.StatusFound)
}

// Callback handles the provider's redirect back to RedirectURL. It checks state
// against the login cookie (400 if missing or different), answers 403 for
// error=access_denied, exchanges the code (502 on failure) and calls OnLogin.
func (c *Client) Callback(w http.ResponseWriter, r *http.Request) {
	q := r.URL.Query()

	cookie, err := r.Cookie(loginCookie)
	if err != nil {
		http.Error(w, "login session missing or expired", http.StatusBadRequest)
		return
	}
	parts := strings.Split(cookie.Value, ".")
	if len(parts) != 3 || subtle.ConstantTimeCompare([]byte(parts[0]), []byte(q.Get("state"))) != 1 {
		http.Error(w, "invalid state", http.StatusBadRequest)
		return
	}
	verifier, nonce := parts[1], parts[2]

	// One login attempt, one use: delete the cookie whatever happens next.
	http.SetCookie(w, &http.Cookie{Name: loginCookie, Value: "", Path: "/", MaxAge: -1, HttpOnly: true, Secure: true, SameSite: http.SameSiteLaxMode})

	if e := q.Get("error"); e != "" {
		if e == "access_denied" {
			http.Error(w, "login cancelled", http.StatusForbidden)
			return
		}
		http.Error(w, "login failed", http.StatusBadGateway)
		return
	}
	code := q.Get("code")
	if code == "" {
		http.Error(w, "missing code", http.StatusBadRequest)
		return
	}

	tok, err := c.Exchange(r.Context(), code, verifier)
	if err != nil {
		http.Error(w, "login failed", http.StatusBadGateway)
		return
	}
	if c.OnLogin != nil {
		c.OnLogin(w, r, tok, nonce)
		return
	}
	fmt.Fprintln(w, "logged in")
}

// Exchange trades an authorization code for tokens at TokenURL (RFC 6749
// section 4.1.3 plus the PKCE code_verifier). A confidential client
// authenticates with HTTP Basic; a public client sends only client_id.
func (c *Client) Exchange(ctx context.Context, code, verifier string) (*TokenResponse, error) {
	form := url.Values{
		"grant_type":    {"authorization_code"},
		"code":          {code},
		"redirect_uri":  {c.RedirectURL},
		"code_verifier": {verifier},
	}
	if c.ClientSecret == "" {
		form.Set("client_id", c.ClientID)
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, c.TokenURL, strings.NewReader(form.Encode()))
	if err != nil {
		return nil, err
	}
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	req.Header.Set("Accept", "application/json")
	if c.ClientSecret != "" {
		// RFC 6749 2.3.1: id and secret are form-encoded before Basic encoding.
		req.SetBasicAuth(url.QueryEscape(c.ClientID), url.QueryEscape(c.ClientSecret))
	}

	hc := c.HTTP
	if hc == nil {
		hc = &http.Client{Timeout: 10 * time.Second}
	}
	resp, err := hc.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	body, err := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	if err != nil {
		return nil, err
	}

	if resp.StatusCode != http.StatusOK {
		var e struct {
			Error       string `json:"error"`
			Description string `json:"error_description"`
		}
		_ = json.Unmarshal(body, &e) // best effort: some servers send HTML
		return nil, &TokenError{Status: resp.StatusCode, Code: e.Error, Description: e.Description}
	}
	var tok TokenResponse
	if err := json.Unmarshal(body, &tok); err != nil {
		return nil, fmt.Errorf("token endpoint: decode response: %w", err)
	}
	if tok.AccessToken == "" {
		return nil, errors.New("token endpoint: response has no access_token")
	}
	return &tok, nil
}
