package solution

import (
	"encoding/base64"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"
)

// fakeClock is a settable clock, safe to read from several goroutines.
type fakeClock struct {
	mu sync.Mutex
	t  time.Time
}

func newClock() *fakeClock {
	return &fakeClock{t: time.Date(2026, 1, 1, 9, 0, 0, 0, time.UTC)}
}

func (c *fakeClock) Now() time.Time {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.t
}

func (c *fakeClock) Advance(d time.Duration) {
	c.mu.Lock()
	defer c.mu.Unlock()
	c.t = c.t.Add(d)
}

// whoami writes the authenticated user ID, or 500 if there is none.
var whoami = http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
	id, ok := UserFrom(r.Context())
	if !ok {
		http.Error(w, "no user in context", http.StatusInternalServerError)
		return
	}
	_, _ = w.Write([]byte(id))
})

func sessionCookie(t *testing.T, rec *httptest.ResponseRecorder) *http.Cookie {
	t.Helper()
	for _, c := range rec.Result().Cookies() {
		if c.Name == CookieName {
			return c
		}
	}
	t.Fatalf("no %s cookie in response, Set-Cookie = %q", CookieName, rec.Header().Values("Set-Cookie"))
	return nil
}

func TestBasicAuth(t *testing.T) {
	h := BasicAuth(map[string]string{"alice": "s3cret", "bob": "hunter2"}, "admin")(whoami)

	cases := []struct {
		name       string
		user, pass string
		setAuth    bool
		wantCode   int
	}{
		{"no header", "", "", false, http.StatusUnauthorized},
		{"wrong password", "alice", "nope", true, http.StatusUnauthorized},
		{"unknown user", "mallory", "s3cret", true, http.StatusUnauthorized},
		{"other user's password", "alice", "hunter2", true, http.StatusUnauthorized},
		{"correct", "alice", "s3cret", true, http.StatusOK},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			req := httptest.NewRequest("GET", "/admin", nil)
			if tc.setAuth {
				req.SetBasicAuth(tc.user, tc.pass)
			}
			rec := httptest.NewRecorder()
			h.ServeHTTP(rec, req)
			if rec.Code != tc.wantCode {
				t.Fatalf("status = %d, want %d", rec.Code, tc.wantCode)
			}
			if tc.wantCode == http.StatusUnauthorized {
				if got := rec.Header().Get("WWW-Authenticate"); !strings.HasPrefix(got, `Basic realm="admin"`) {
					t.Fatalf("WWW-Authenticate = %q, want it to start with Basic realm=\"admin\"", got)
				}
			} else if rec.Body.String() != tc.user {
				t.Fatalf("UserFrom = %q, want %q", rec.Body.String(), tc.user)
			}
		})
	}
}

func TestNewSessionIDUnique(t *testing.T) {
	seen := make(map[string]bool)
	for i := 0; i < 1000; i++ {
		id, err := NewSessionID()
		if err != nil {
			t.Fatal(err)
		}
		raw, err := base64.RawURLEncoding.DecodeString(id)
		if err != nil || len(raw) != 32 {
			t.Fatalf("id %q: want 32 bytes, unpadded base64url (err %v, %d bytes)", id, err, len(raw))
		}
		if seen[id] {
			t.Fatalf("duplicate id %q", id)
		}
		seen[id] = true
	}
}

func TestSetSessionCookie(t *testing.T) {
	rec := httptest.NewRecorder()
	SetSessionCookie(rec, "abc")
	c := sessionCookie(t, rec)
	if c.Value != "abc" {
		t.Errorf("Value = %q, want abc", c.Value)
	}
	if !c.HttpOnly {
		t.Error("HttpOnly not set: JavaScript (and any XSS) could read the session")
	}
	if !c.Secure {
		t.Error("Secure not set: the cookie would be sent over plain HTTP")
	}
	if c.SameSite != http.SameSiteLaxMode {
		t.Errorf("SameSite = %v, want Lax", c.SameSite)
	}
	if c.Path != "/" || c.Domain != "" {
		t.Errorf("Path = %q, Domain = %q; __Host- cookies need Path=/ and no Domain", c.Path, c.Domain)
	}
	if !strings.HasPrefix(CookieName, "__Host-") {
		t.Errorf("CookieName = %q, want the __Host- prefix", CookieName)
	}
}

func TestStoreCreateGetDelete(t *testing.T) {
	clock := newClock()
	s := NewStore(30*time.Minute, 8*time.Hour, clock.Now)
	sess, err := s.Create("u1")
	if err != nil {
		t.Fatal(err)
	}
	if sess.ID == "" || sess.UserID != "u1" || !sess.CreatedAt.Equal(clock.Now()) {
		t.Fatalf("Create = %+v", sess)
	}
	clock.Advance(time.Minute)
	got, ok := s.Get(sess.ID)
	if !ok || got.UserID != "u1" {
		t.Fatalf("Get = %+v, %v; want the session", got, ok)
	}
	if !got.LastSeen.Equal(clock.Now()) {
		t.Fatalf("LastSeen = %v, want it bumped to %v", got.LastSeen, clock.Now())
	}
	if _, ok := s.Get("no-such-id"); ok {
		t.Fatal("Get of an unknown id succeeded")
	}
	s.Delete(sess.ID)
	if _, ok := s.Get(sess.ID); ok {
		t.Fatal("Get after Delete succeeded")
	}
}

func TestStoreIdleTimeout(t *testing.T) {
	clock := newClock()
	s := NewStore(30*time.Minute, 8*time.Hour, clock.Now)
	sess, _ := s.Create("u1")

	// Activity every 20 minutes keeps it alive, even past 30 minutes in total.
	for i := 0; i < 3; i++ {
		clock.Advance(20 * time.Minute)
		if _, ok := s.Get(sess.ID); !ok {
			t.Fatalf("session expired after %d active periods; Get must bump LastSeen", i+1)
		}
	}
	clock.Advance(31 * time.Minute)
	if _, ok := s.Get(sess.ID); ok {
		t.Fatal("session survived 31 idle minutes with IdleTimeout 30m")
	}
	clock.Advance(-31 * time.Minute)
	if _, ok := s.Get(sess.ID); ok {
		t.Fatal("expired session was not deleted from the store")
	}
}

func TestStoreAbsoluteTimeout(t *testing.T) {
	clock := newClock()
	s := NewStore(30*time.Minute, 2*time.Hour, clock.Now)
	sess, _ := s.Create("u1")

	for i := 0; i < 6; i++ { // 6 x 20m = 2h exactly: still alive
		clock.Advance(20 * time.Minute)
		if _, ok := s.Get(sess.ID); !ok {
			t.Fatalf("session expired early, after %v", time.Duration(i+1)*20*time.Minute)
		}
	}
	clock.Advance(time.Minute)
	if _, ok := s.Get(sess.ID); ok {
		t.Fatal("session survived past AbsoluteTimeout despite activity")
	}
}

func TestRequireSession(t *testing.T) {
	s := NewStore(30*time.Minute, 8*time.Hour, newClock().Now)
	sess, _ := s.Create("u42")
	h := RequireSession(s)(whoami)

	cases := []struct {
		name     string
		cookie   string
		wantCode int
	}{
		{"no cookie", "", http.StatusUnauthorized},
		{"unknown id", "forged", http.StatusUnauthorized},
		{"valid", sess.ID, http.StatusOK},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			req := httptest.NewRequest("GET", "/me", nil)
			if tc.cookie != "" {
				req.AddCookie(&http.Cookie{Name: CookieName, Value: tc.cookie})
			}
			rec := httptest.NewRecorder()
			h.ServeHTTP(rec, req)
			if rec.Code != tc.wantCode {
				t.Fatalf("status = %d, want %d", rec.Code, tc.wantCode)
			}
			if tc.wantCode == http.StatusOK && rec.Body.String() != "u42" {
				t.Fatalf("UserFrom = %q, want u42", rec.Body.String())
			}
		})
	}
}

func TestLoginRotatesSession(t *testing.T) {
	s := NewStore(30*time.Minute, 8*time.Hour, newClock().Now)

	// An attacker plants a session ID in the victim's browser (fixation).
	planted, _ := s.Create("anonymous")

	req := httptest.NewRequest("POST", "/login", nil)
	req.AddCookie(&http.Cookie{Name: CookieName, Value: planted.ID})
	rec := httptest.NewRecorder()
	sess, err := Login(s, rec, req, "u1")
	if err != nil {
		t.Fatal(err)
	}
	if sess.ID == planted.ID {
		t.Fatal("Login reused the existing session ID")
	}
	if _, ok := s.Get(planted.ID); ok {
		t.Fatal("old session still valid after Login")
	}
	if got, ok := s.Get(sess.ID); !ok || got.UserID != "u1" {
		t.Fatalf("new session = %+v, %v; want user u1", got, ok)
	}
	if c := sessionCookie(t, rec); c.Value != sess.ID {
		t.Fatalf("cookie value = %q, want the new session ID", c.Value)
	}
}

func TestLogout(t *testing.T) {
	s := NewStore(30*time.Minute, 8*time.Hour, newClock().Now)
	sess, _ := s.Create("u1")

	req := httptest.NewRequest("POST", "/logout", nil)
	req.AddCookie(&http.Cookie{Name: CookieName, Value: sess.ID})
	rec := httptest.NewRecorder()
	Logout(s, rec, req)

	if _, ok := s.Get(sess.ID); ok {
		t.Fatal("session still valid on the server after Logout")
	}
	c := sessionCookie(t, rec)
	if c.MaxAge >= 0 || c.Value != "" {
		t.Fatalf("cookie = %+v; want empty value and Max-Age=0 so the browser deletes it", c)
	}
	if c.Path != "/" || !c.Secure {
		t.Fatalf("cookie Path = %q, Secure = %v; must match the original attributes", c.Path, c.Secure)
	}
}

func TestStoreConcurrent(t *testing.T) {
	s := NewStore(30*time.Minute, 8*time.Hour, newClock().Now)
	var wg sync.WaitGroup
	ids := make(chan string, 200)
	for g := 0; g < 20; g++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for i := 0; i < 10; i++ {
				sess, err := s.Create("u")
				if err != nil {
					t.Error(err)
					return
				}
				if _, ok := s.Get(sess.ID); !ok {
					t.Error("Get right after Create failed")
					return // one report per goroutine is enough
				}
				ids <- sess.ID
			}
		}()
	}
	wg.Wait()
	close(ids)

	seen := make(map[string]bool)
	for id := range ids {
		if seen[id] {
			t.Fatalf("duplicate session id %q", id)
		}
		seen[id] = true
		s.Delete(id)
	}
	if len(seen) != 200 {
		t.Fatalf("got %d sessions, want 200", len(seen))
	}
}
