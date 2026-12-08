// Package solution: HTTP Basic auth and cookie-based server-side sessions.
package solution

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"crypto/subtle"
	"encoding/base64"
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
func BasicAuth(users map[string]string, realm string) Middleware {
	return func(next http.Handler) http.Handler {
		return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			user, pass, ok := r.BasicAuth()
			if !ok || !checkCredentials(users, user, pass) {
				w.Header().Set("WWW-Authenticate", `Basic realm="`+realm+`", charset="UTF-8"`)
				http.Error(w, "unauthorized", http.StatusUnauthorized)
				return
			}
			next.ServeHTTP(w, withUser(r, user))
		})
	}
}

// checkCredentials compares the username and password against every entry in
// constant time. Hashing first makes both sides the same length, so
// ConstantTimeCompare doesn't leak the expected length either.
func checkCredentials(users map[string]string, user, pass string) bool {
	gotU := sha256.Sum256([]byte(user))
	gotP := sha256.Sum256([]byte(pass))
	match := 0
	for u, p := range users {
		wantU := sha256.Sum256([]byte(u))
		wantP := sha256.Sum256([]byte(p))
		match |= subtle.ConstantTimeCompare(gotU[:], wantU[:]) & subtle.ConstantTimeCompare(gotP[:], wantP[:])
	}
	return match == 1
}

// NewSessionID returns 32 bytes from crypto/rand, base64url-encoded without
// padding (43 characters). Unguessable, opaque, and safe in a cookie.
func NewSessionID() (string, error) {
	b := make([]byte, 32)
	if _, err := rand.Read(b); err != nil {
		return "", err
	}
	return base64.RawURLEncoding.EncodeToString(b), nil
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
func (s *Store) Create(userID string) (Session, error) {
	id, err := NewSessionID()
	if err != nil {
		return Session{}, err
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	now := s.now()
	sess := Session{ID: id, UserID: userID, CreatedAt: now, LastSeen: now}
	s.sessions[id] = sess
	return sess, nil
}

// Get returns the session for id if it exists and has passed neither the idle
// nor the absolute timeout, and bumps its LastSeen. Expired sessions are deleted.
func (s *Store) Get(id string) (Session, bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	sess, ok := s.sessions[id]
	if !ok {
		return Session{}, false
	}
	now := s.now()
	if now.Sub(sess.LastSeen) > s.IdleTimeout || now.Sub(sess.CreatedAt) > s.AbsoluteTimeout {
		delete(s.sessions, id)
		return Session{}, false
	}
	sess.LastSeen = now
	s.sessions[id] = sess
	return sess, true
}

// Delete removes the session. Deleting an unknown ID is a no-op.
func (s *Store) Delete(id string) {
	s.mu.Lock()
	defer s.mu.Unlock()
	delete(s.sessions, id)
}

// CookieName uses the __Host- prefix: browsers accept it only with Secure,
// Path=/ and no Domain, so a subdomain can't set or overwrite it.
const CookieName = "__Host-session"

// SetSessionCookie sends the session ID as an HttpOnly, Secure, SameSite=Lax
// cookie for the whole site. No Max-Age: the server enforces the timeouts.
func SetSessionCookie(w http.ResponseWriter, id string) {
	http.SetCookie(w, &http.Cookie{
		Name:     CookieName,
		Value:    id,
		Path:     "/",
		HttpOnly: true,
		Secure:   true,
		SameSite: http.SameSiteLaxMode,
	})
}

// ClearSessionCookie tells the browser to delete the session cookie. The
// attributes must match the ones it was set with.
func ClearSessionCookie(w http.ResponseWriter) {
	http.SetCookie(w, &http.Cookie{
		Name:     CookieName,
		Value:    "",
		Path:     "/",
		MaxAge:   -1, // sends Max-Age=0
		HttpOnly: true,
		Secure:   true,
		SameSite: http.SameSiteLaxMode,
	})
}

// RequireSession answers 401 unless the request carries a cookie for a live
// session; otherwise it stores the session's user ID via UserFrom and calls next.
func RequireSession(store *Store) Middleware {
	return func(next http.Handler) http.Handler {
		return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			c, err := r.Cookie(CookieName)
			if err != nil {
				http.Error(w, "unauthorized", http.StatusUnauthorized)
				return
			}
			sess, ok := store.Get(c.Value)
			if !ok {
				http.Error(w, "unauthorized", http.StatusUnauthorized)
				return
			}
			next.ServeHTTP(w, withUser(r, sess.UserID))
		})
	}
}

// Login is called after the credentials have been checked. It deletes any
// session the request already carries (defeating session fixation), creates a
// new one for userID and sets the cookie.
func Login(store *Store, w http.ResponseWriter, r *http.Request, userID string) (Session, error) {
	if c, err := r.Cookie(CookieName); err == nil {
		store.Delete(c.Value)
	}
	sess, err := store.Create(userID)
	if err != nil {
		return Session{}, err
	}
	SetSessionCookie(w, sess.ID)
	return sess, nil
}

// Logout deletes the server-side session (so a stolen copy of the cookie stops
// working) and expires the cookie in the browser.
func Logout(store *Store, w http.ResponseWriter, r *http.Request) {
	if c, err := r.Cookie(CookieName); err == nil {
		store.Delete(c.Value)
	}
	ClearSessionCookie(w)
}
