// Package exercise: a small JSON API on the standard library's net/http.
package exercise

import (
	"encoding/json"
	"net/http"
	"sync"
)

type Todo struct {
	ID    int    `json:"id"`
	Title string `json:"title"`
	Done  bool   `json:"done"`
}

// Store is given; the lesson is about the HTTP layer.
type Store struct {
	mu     sync.Mutex
	nextID int
	todos  map[int]Todo
}

func NewStore() *Store {
	return &Store{nextID: 1, todos: make(map[int]Todo)}
}

func (s *Store) Create(title string) Todo {
	s.mu.Lock()
	defer s.mu.Unlock()
	t := Todo{ID: s.nextID, Title: title}
	s.todos[t.ID] = t
	s.nextID++
	return t
}

func (s *Store) Get(id int) (Todo, bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	t, ok := s.todos[id]
	return t, ok
}

// List returns todos ordered by id.
func (s *Store) List() []Todo {
	s.mu.Lock()
	defer s.mu.Unlock()
	out := make([]Todo, 0, len(s.todos))
	for id := 1; id < s.nextID; id++ {
		if t, ok := s.todos[id]; ok {
			out = append(out, t)
		}
	}
	return out
}

func (s *Store) Delete(id int) bool {
	s.mu.Lock()
	defer s.mu.Unlock()
	_, ok := s.todos[id]
	delete(s.todos, id)
	return ok
}

// writeJSON and writeError are given helpers.
func writeJSON(w http.ResponseWriter, status int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(v)
}

func writeError(w http.ResponseWriter, status int, msg string) {
	writeJSON(w, status, map[string]string{"error": msg})
}

// NewServer wires the routes:
//
//	GET    /todos       -> 200, JSON array (empty array, not null, when there are none)
//	POST   /todos       -> 201, created todo; 400 on bad JSON or empty title
//	GET    /todos/{id}  -> 200, todo; 400 on a non-numeric id; 404 if missing
//	DELETE /todos/{id}  -> 204, no body; 404 if missing
func NewServer(store *Store) http.Handler {
	mux := http.NewServeMux()

	// TODO: register the four routes with Go 1.22+ patterns, e.g.
	//   mux.HandleFunc("GET /todos/{id}", func(w http.ResponseWriter, r *http.Request) { ... })
	// Read the path value with r.PathValue("id") and strconv.Atoi.
	// Decode POST bodies with json.NewDecoder(r.Body).Decode(&in).
	// Use writeJSON / writeError for every response except the 204.

	return mux
}
