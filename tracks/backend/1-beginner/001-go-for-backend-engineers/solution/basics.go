// Package solution: Go idioms a backend engineer meets on day one.
package solution

import (
	"errors"
	"fmt"
	"sort"
	"strings"
	"sync"
	"unicode"
)

// WordCount counts words case-insensitively. A word is a run of letters.
func WordCount(text string) map[string]int {
	counts := make(map[string]int)
	words := strings.FieldsFunc(strings.ToLower(text), func(r rune) bool {
		return !unicode.IsLetter(r)
	})
	for _, w := range words {
		counts[w]++
	}
	return counts
}

// WordFreq is one row of a TopN result.
type WordFreq struct {
	Word  string
	Count int
}

// TopN returns the n most frequent words, highest count first, ties by word ascending.
func TopN(counts map[string]int, n int) []WordFreq {
	if n <= 0 {
		return []WordFreq{} // a negative n would otherwise panic on freqs[:n]
	}
	freqs := make([]WordFreq, 0, len(counts))
	for w, c := range counts {
		freqs = append(freqs, WordFreq{Word: w, Count: c})
	}
	sort.Slice(freqs, func(i, j int) bool {
		if freqs[i].Count != freqs[j].Count {
			return freqs[i].Count > freqs[j].Count
		}
		return freqs[i].Word < freqs[j].Word
	})
	if n < len(freqs) {
		freqs = freqs[:n]
	}
	return freqs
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
type MemoryStore struct {
	mu    sync.RWMutex
	users map[int]User
}

func NewMemoryStore() *MemoryStore {
	return &MemoryStore{users: make(map[int]User)}
}

// Get returns an error wrapping ErrNotFound for an unknown id.
func (s *MemoryStore) Get(id int) (User, error) {
	s.mu.RLock()
	defer s.mu.RUnlock()
	u, ok := s.users[id]
	if !ok {
		return User{}, fmt.Errorf("user %d: %w", id, ErrNotFound)
	}
	return u, nil
}

// Put stores u, or returns an error wrapping ErrInvalid if the email is empty.
func (s *MemoryStore) Put(u User) error {
	if u.Email == "" {
		return fmt.Errorf("user %d: empty email: %w", u.ID, ErrInvalid)
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	s.users[u.ID] = u
	return nil
}
