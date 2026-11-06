// Package exercise: Go idioms a backend engineer meets on day one.
package exercise

import (
	"errors"
)

// WordCount counts words case-insensitively. A word is a run of letters.
// Hint: strings.ToLower, strings.FieldsFunc, unicode.IsLetter.
func WordCount(text string) map[string]int {
	// TODO
	return nil
}

// WordFreq is one row of a TopN result.
type WordFreq struct {
	Word  string
	Count int
}

// TopN returns the n most frequent words, highest count first, ties by word ascending.
// Hint: build a slice, then sort.Slice with a two-level comparison.
func TopN(counts map[string]int, n int) []WordFreq {
	// TODO
	return nil
}

// Sentinel errors: callers check them with errors.Is.
var (
	ErrNotFound = errors.New("not found")
	ErrInvalid  = errors.New("invalid")
)

type User struct {
	ID    int
	Email string
}

// UserStore is the interface handlers depend on, so tests can swap implementations.
type UserStore interface {
	Get(id int) (User, error)
	Put(u User) error
}

// MemoryStore is a UserStore that is safe for concurrent use.
// TODO: add a sync.RWMutex and a map[int]User.
type MemoryStore struct {
}

func NewMemoryStore() *MemoryStore {
	// TODO: initialize the map (a nil map panics on write).
	return &MemoryStore{}
}

// Get returns an error wrapping ErrNotFound for an unknown id.
// Hint: fmt.Errorf("user %d: %w", id, ErrNotFound)
func (s *MemoryStore) Get(id int) (User, error) {
	// TODO: read-lock, look up, wrap ErrNotFound if missing.
	return User{}, nil
}

// Put stores u, or returns an error wrapping ErrInvalid if the email is empty.
func (s *MemoryStore) Put(u User) error {
	// TODO: validate, then write-lock and store.
	return nil
}
