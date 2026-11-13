package exercise

import (
	"errors"
	"reflect"
	"sync"
	"testing"
)

func TestWordCount(t *testing.T) {
	got := WordCount("Go go GO! Rust, go... rust?")
	want := map[string]int{"go": 4, "rust": 2}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("WordCount = %v, want %v", got, want)
	}
}

func TestTopN(t *testing.T) {
	counts := map[string]int{"b": 2, "a": 2, "c": 5, "d": 1}
	got := TopN(counts, 3)
	want := []WordFreq{{"c", 5}, {"a", 2}, {"b", 2}}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("TopN = %v, want %v", got, want)
	}
	if len(TopN(counts, 10)) != 4 {
		t.Fatal("TopN with n > len should return everything")
	}
	if got := TopN(counts, -1); len(got) != 0 {
		t.Fatalf("TopN with n < 0 = %v, want empty", got)
	}
}

func TestMemoryStoreImplementsUserStore(t *testing.T) {
	var _ UserStore = NewMemoryStore()
}

func TestMemoryStoreGetPut(t *testing.T) {
	s := NewMemoryStore()
	if err := s.Put(User{ID: 1, Email: "ada@example.com"}); err != nil {
		t.Fatalf("Put: %v", err)
	}
	u, err := s.Get(1)
	if err != nil || u.Email != "ada@example.com" {
		t.Fatalf("Get(1) = %v, %v", u, err)
	}
}

func TestMemoryStoreErrors(t *testing.T) {
	s := NewMemoryStore()
	if _, err := s.Get(99); !errors.Is(err, ErrNotFound) {
		t.Fatalf("Get(99) error = %v, want wrapping ErrNotFound", err)
	}
	if err := s.Put(User{ID: 2}); !errors.Is(err, ErrInvalid) {
		t.Fatalf("Put(empty email) error = %v, want wrapping ErrInvalid", err)
	}
}

// Run with: go test -race ./...
func TestMemoryStoreConcurrent(t *testing.T) {
	s := NewMemoryStore()
	var wg sync.WaitGroup
	for i := 0; i < 100; i++ {
		wg.Add(1)
		go func(id int) {
			defer wg.Done()
			_ = s.Put(User{ID: id, Email: "x@example.com"})
			_, _ = s.Get(id)
		}(i)
	}
	wg.Wait()
}
