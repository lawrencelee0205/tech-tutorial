package exercise

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"sync"
	"testing"
)

// RFC 7636 Appendix B test vector.
const (
	rfcVerifier  = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
	rfcChallenge = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
)

func TestChallengeRFC7636Vector(t *testing.T) {
	if got := Challenge(rfcVerifier); got != rfcChallenge {
		t.Fatalf("Challenge(%q) = %q, want %q", rfcVerifier, got, rfcChallenge)
	}
}

func TestNewPKCE(t *testing.T) {
	v1, c1, err := NewPKCE()
	if err != nil {
		t.Fatal(err)
	}
	if len(v1) < 43 || len(v1) > 128 {
		t.Fatalf("verifier length %d, want 43..128", len(v1))
	}
	for _, r := range v1 {
		if !(r >= 'A' && r <= 'Z' || r >= 'a' && r <= 'z' || r >= '0' && r <= '9' || strings.ContainsRune("-._~", r)) {
			t.Fatalf("verifier %q has character %q outside [A-Za-z0-9-._~]", v1, r)
		}
	}
	if c1 != Challenge(v1) {
		t.Fatalf("challenge %q != Challenge(verifier) %q", c1, Challenge(v1))
	}
	v2, _, _ := NewPKCE()
	if v1 == v2 {
		t.Fatal("two calls returned the same verifier; use crypto/rand")
	}
}

func TestAuthCodeURL(t *testing.T) {
	c := &Client{
		ClientID:    "my-app",
		AuthURL:     "https://idp.example/authorize?prompt=login",
		RedirectURL: "http://localhost:8080/callback",
		Scopes:      []string{"openid", "email"},
	}
	raw := c.AuthCodeURL("st&ate", "chal", "n1")
	u, err := url.Parse(raw)
	if err != nil {
		t.Fatal(err)
	}
	if u.Host != "idp.example" || u.Path != "/authorize" {
		t.Fatalf("URL %q does not point at the authorization endpoint", raw)
	}
	q := u.Query()
	for k, want := range map[string]string{
		"response_type":         "code",
		"client_id":             "my-app",
		"redirect_uri":          "http://localhost:8080/callback",
		"scope":                 "openid email",
		"state":                 "st&ate",
		"code_challenge":        "chal",
		"code_challenge_method": "S256",
		"nonce":                 "n1",
		"prompt":                "login", // existing query is kept
	} {
		if got := q.Get(k); got != want {
			t.Errorf("%s = %q, want %q", k, got, want)
		}
	}
	if !strings.Contains(u.RawQuery, "redirect_uri=http%3A%2F%2Flocalhost%3A8080%2Fcallback") {
		t.Errorf("redirect_uri is not URL-encoded in %q", u.RawQuery)
	}
}

// fakeIdP is a minimal authorization server: it remembers the code_challenge
// from the authorization request and checks the token request against it.
type fakeIdP struct {
	t      *testing.T
	srv    *httptest.Server
	client *Client

	mu        sync.Mutex
	challenge string
	requests  int
}

func newFakeIdP(t *testing.T) *fakeIdP {
	f := &fakeIdP{t: t}
	f.srv = httptest.NewServer(http.HandlerFunc(f.token))
	t.Cleanup(f.srv.Close)
	f.client = &Client{
		ClientID:     "my-app",
		ClientSecret: "s3cret",
		AuthURL:      f.srv.URL + "/authorize",
		TokenURL:     f.srv.URL + "/token",
		RedirectURL:  "http://localhost:8080/callback",
		Scopes:       []string{"openid", "email"},
		HTTP:         f.srv.Client(),
	}
	return f
}

func (f *fakeIdP) tokenRequests() int {
	f.mu.Lock()
	defer f.mu.Unlock()
	return f.requests
}

func (f *fakeIdP) token(w http.ResponseWriter, r *http.Request) {
	f.mu.Lock()
	f.requests++
	challenge := f.challenge
	f.mu.Unlock()

	fail := func(msg string) {
		f.t.Errorf("token request: %s", msg)
		w.WriteHeader(http.StatusBadRequest)
		_ = json.NewEncoder(w).Encode(map[string]string{"error": "invalid_request", "error_description": msg})
	}
	if r.Method != http.MethodPost || r.URL.Path != "/token" {
		fail("want POST /token, got " + r.Method + " " + r.URL.Path)
		return
	}
	if ct := r.Header.Get("Content-Type"); ct != "application/x-www-form-urlencoded" {
		fail("Content-Type = " + ct)
		return
	}
	if id, secret, ok := r.BasicAuth(); !ok || id != "my-app" || secret != "s3cret" {
		fail("missing or wrong client credentials in Basic auth")
		return
	}
	if err := r.ParseForm(); err != nil {
		fail(err.Error())
		return
	}
	for k, want := range map[string]string{
		"grant_type":   "authorization_code",
		"code":         "the-code",
		"redirect_uri": "http://localhost:8080/callback",
	} {
		if got := r.PostForm.Get(k); got != want {
			fail(k + " = " + got + ", want " + want)
			return
		}
	}
	if v := r.PostForm.Get("code_verifier"); challenge == "" || Challenge(v) != challenge {
		w.WriteHeader(http.StatusBadRequest)
		_ = json.NewEncoder(w).Encode(map[string]string{"error": "invalid_grant", "error_description": "PKCE verification failed"})
		return
	}
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(map[string]any{
		"access_token": "at-123", "token_type": "Bearer", "expires_in": 3600,
		"refresh_token": "rt-456", "id_token": "header.payload.sig", "scope": "openid email",
	})
}

// login runs Login, plays the provider's part of the authorization request, and
// returns the cookies set and the query of the redirect.
func (f *fakeIdP) login() ([]*http.Cookie, url.Values) {
	f.t.Helper()
	rec := httptest.NewRecorder()
	f.client.Login(rec, httptest.NewRequest("GET", "/login", nil))
	if rec.Code != http.StatusFound {
		f.t.Fatalf("Login status = %d, want 302", rec.Code)
	}
	loc, err := url.Parse(rec.Header().Get("Location"))
	if err != nil || !strings.HasPrefix(loc.String(), f.client.AuthURL+"?") {
		f.t.Fatalf("Login redirected to %q, want the AuthURL", rec.Header().Get("Location"))
	}
	q := loc.Query()
	f.mu.Lock()
	f.challenge = q.Get("code_challenge")
	f.mu.Unlock()
	return rec.Result().Cookies(), q
}

func callback(c *Client, query string, cookies []*http.Cookie) *httptest.ResponseRecorder {
	req := httptest.NewRequest("GET", "/callback?"+query, nil)
	for _, ck := range cookies {
		req.AddCookie(ck)
	}
	rec := httptest.NewRecorder()
	c.Callback(rec, req)
	return rec
}

func TestLoginSetsCookieAndRedirects(t *testing.T) {
	f := newFakeIdP(t)
	cookies, q := f.login()
	if q.Get("state") == "" || q.Get("nonce") == "" || q.Get("code_challenge_method") != "S256" {
		t.Fatalf("authorization request missing state, nonce or S256: %v", q)
	}
	if len(cookies) != 1 {
		t.Fatalf("Login set %d cookies, want 1", len(cookies))
	}
	ck := cookies[0]
	if !ck.HttpOnly || !ck.Secure || ck.SameSite != http.SameSiteLaxMode || ck.MaxAge <= 0 || ck.MaxAge > 600 {
		t.Fatalf("cookie %+v: want HttpOnly, Secure, SameSite=Lax and 0 < MaxAge <= 600", ck)
	}
	if strings.Contains(ck.Value, q.Get("code_challenge")) {
		t.Fatal("cookie should hold the verifier, not the challenge")
	}
	_, q2 := f.login()
	if q.Get("state") == q2.Get("state") || q.Get("nonce") == q2.Get("nonce") {
		t.Fatal("state and nonce must be fresh for every login")
	}
}

func TestFullFlow(t *testing.T) {
	f := newFakeIdP(t)
	var got *TokenResponse
	var gotNonce string
	f.client.OnLogin = func(w http.ResponseWriter, r *http.Request, tok *TokenResponse, nonce string) {
		got, gotNonce = tok, nonce
		w.WriteHeader(http.StatusNoContent)
	}

	cookies, q := f.login()
	rec := callback(f.client, "code=the-code&state="+url.QueryEscape(q.Get("state")), cookies)

	if rec.Code != http.StatusNoContent {
		t.Fatalf("Callback status = %d (%s), want OnLogin's 204", rec.Code, rec.Body.String())
	}
	if got == nil || got.AccessToken != "at-123" || got.RefreshToken != "rt-456" || got.IDToken != "header.payload.sig" || got.ExpiresIn != 3600 {
		t.Fatalf("OnLogin got %+v, want the tokens from the token endpoint", got)
	}
	if gotNonce != q.Get("nonce") {
		t.Fatalf("OnLogin nonce = %q, want the one sent to the provider %q", gotNonce, q.Get("nonce"))
	}
	cleared := false
	for _, ck := range rec.Result().Cookies() {
		if ck.Name == cookies[0].Name && ck.MaxAge < 0 {
			cleared = true
		}
	}
	if !cleared {
		t.Error("Callback should delete the login cookie (MaxAge < 0)")
	}
}

func TestCallbackRejectsBadState(t *testing.T) {
	f := newFakeIdP(t)
	cookies, q := f.login()
	cases := map[string]struct {
		query   string
		cookies []*http.Cookie
	}{
		"state mismatch": {"code=the-code&state=attacker", cookies},
		"missing state":  {"code=the-code", cookies},
		"missing cookie": {"code=the-code&state=" + url.QueryEscape(q.Get("state")), nil},
	}
	for name, tc := range cases {
		t.Run(name, func(t *testing.T) {
			rec := callback(f.client, tc.query, tc.cookies)
			if rec.Code != http.StatusBadRequest {
				t.Fatalf("status = %d, want 400", rec.Code)
			}
		})
	}
	if n := f.tokenRequests(); n != 0 {
		t.Fatalf("%d token requests made, want 0: never exchange a code before state is verified", n)
	}
}

func TestCallbackAccessDenied(t *testing.T) {
	f := newFakeIdP(t)
	cookies, q := f.login()
	rec := callback(f.client, "error=access_denied&state="+url.QueryEscape(q.Get("state")), cookies)
	if rec.Code != http.StatusForbidden {
		t.Fatalf("status = %d, want 403", rec.Code)
	}
	if n := f.tokenRequests(); n != 0 {
		t.Fatalf("%d token requests made, want 0", n)
	}
}

func TestExchangeWrongVerifier(t *testing.T) {
	f := newFakeIdP(t)
	f.login() // the IdP now holds a challenge for a verifier we don't send
	_, err := f.client.Exchange(context.Background(), "the-code", rfcVerifier)
	var te *TokenError
	if !errors.As(err, &te) || te.Code != "invalid_grant" || te.Status != http.StatusBadRequest {
		t.Fatalf("err = %v, want a *TokenError with Status 400 and Code invalid_grant", err)
	}
}

func TestExchangeUsesContext(t *testing.T) {
	f := newFakeIdP(t)
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	_, err := f.client.Exchange(ctx, "the-code", rfcVerifier)
	if !errors.Is(err, context.Canceled) {
		t.Fatalf("err = %v, want context.Canceled (build the request with the caller's context)", err)
	}
	if n := f.tokenRequests(); n != 0 {
		t.Fatalf("%d token requests made with a cancelled context, want 0", n)
	}
}
