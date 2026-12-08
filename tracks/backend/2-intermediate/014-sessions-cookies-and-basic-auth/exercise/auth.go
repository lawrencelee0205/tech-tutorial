// Package exercise: HTTP Basic auth and cookie-based server-side sessions.
package exercise

import (
	"context"
	"net/http"
	"sync"
	"time"
)

// Middleware wraps a handler with extra behaviour (see lesson 007).
type Middleware func(http.Handler) http.Handler

type userKey struct{}

// UserFrom returns the authenticated user ID stored by BasicAuth or
// RequireSession, and whether there was one.
func UserFrom(ctx context.Context) (string, bool) {
	id, ok := ctx.Value(userKey{}).(string)
	return id, ok
}

func withUser(r *http.Request, userID string) *http.Request {
	return r.WithContext(context.WithValue(r.Context(), userKey{}, userID))
}

// BasicAuth checks the Authorization: Basic header against users
// (username -> password; plaintext for the demo only, real code compares a hash
// from lesson 013). On failure it answers 401 with a WWW-Authenticate challenge
// for realm. On success it stores the username via UserFrom and calls next.
// Hint: user, pass, ok := r.BasicAuth(). On failure set
// WWW-Authenticate: Basic realm="<realm>", charset="UTF-8", then http.Error(..., 401) and return.
// On success: next.ServeHTTP(w, withUser(r, user)).
func BasicAuth(users map[string]string, realm string) Middleware {
	// TODO
	return func(next http.Handler) http.Handler { return next }
}

// checkCredentials reports whether user/pass matches an entry in users.
// Hint: never use ==, it returns at the first differing byte. Hash both sides
// with sha256.Sum256 (equal lengths), then for every entry
// match |= subtle.ConstantTimeCompare(user...) & subtle.ConstantTimeCompare(pass...).
func checkCredentials(users map[string]string, user, pass string) bool {
	// TODO
	return false
}

// NewSessionID returns 32 bytes from crypto/rand, base64url-encoded without
// padding (43 characters). Unguessable, opaque, and safe in a cookie.
// Hint: rand.Read(b) from crypto/rand, base64.RawURLEncoding.EncodeToString(b).
func NewSessionID() (string, error) {
	// TODO
	return "", nil
}

// Session is the server-side record behind a session cookie.
type Session struct {
	ID        string
	UserID    string
	CreatedAt time.Time
	LastSeen  time.Time
}

// Store is a concurrency-safe, in-memory session store. In production this is a
// shared store (Redis, a database table) so every instance sees every session.
type Store struct {
	IdleTimeout     time.Duration // max time between requests
	AbsoluteTimeout time.Duration // max session lifetime, however active

	now      func() time.Time
	mu       sync.Mutex
	sessions map[string]Session
}

// NewStore returns an empty store. now is the clock; pass nil for time.Now.
func NewStore(idle, absolute time.Duration, now func() time.Time) *Store {
	if now == nil {
		now = time.Now
	}
	return &Store{
		IdleTimeout:     idle,
		AbsoluteTimeout: absolute,
		now:             now,
		sessions:        make(map[string]Session),
	}
}

// Create starts a new session for userID with a fresh random ID.
// Hint: NewSessionID, then under s.mu store Session{ID, UserID, CreatedAt: now, LastSeen: now}.
// Always read the time with s.now(), never time.Now(), so tests can control it.
func (s *Store) Create(userID string) (Session, error) {
	// TODO
	return Session{}, nil
}

// Get returns the session for id if it exists and has passed neither the idle
// nor the absolute timeout, and bumps its LastSeen. Expired sessions are deleted.
// Hint: expired if now.Sub(LastSeen) > IdleTimeout || now.Sub(CreatedAt) > AbsoluteTimeout.
// Session is a value type: write the bumped copy back into the map.
func (s *Store) Get(id string) (Session, bool) {
	// TODO
	return Session{}, false
}

// Delete removes the session. Deleting an unknown ID is a no-op.
func (s *Store) Delete(id string) {
	// TODO
}

// CookieName uses the __Host- prefix: browsers accept it only with Secure,
// Path=/ and no Domain, so a subdomain can't set or overwrite it.
const CookieName = "__Host-session"

// SetSessionCookie sends the session ID as an HttpOnly, Secure, SameSite=Lax
// cookie for the whole site. No Max-Age: the server enforces the timeouts.
// Hint: http.SetCookie(w, &http.Cookie{Name, Value, Path, HttpOnly, Secure, SameSite}).
func SetSessionCookie(w http.ResponseWriter, id string) {
	// TODO
}

// ClearSessionCookie tells the browser to delete the session cookie. The
// attributes must match the ones it was set with.
// Hint: same cookie as SetSessionCookie with Value "" and MaxAge: -1 (sends Max-Age=0).
func ClearSessionCookie(w http.ResponseWriter) {
	// TODO
}

// RequireSession answers 401 unless the request carries a cookie for a live
// session; otherwise it stores the session's user ID via UserFrom and calls next.
// Hint: r.Cookie(CookieName), then store.Get(c.Value).
func RequireSession(store *Store) Middleware {
	// TODO
	return func(next http.Handler) http.Handler { return next }
}

// Login is called after the credentials have been checked. It deletes any
// session the request already carries (defeating session fixation), creates a
// new one for userID and sets the cookie.
func Login(store *Store, w http.ResponseWriter, r *http.Request, userID string) (Session, error) {
	// TODO
	return Session{}, nil
}

// Logout deletes the server-side session (so a stolen copy of the cookie stops
// working) and expires the cookie in the browser.
func Logout(store *Store, w http.ResponseWriter, r *http.Request) {
	// TODO
}
