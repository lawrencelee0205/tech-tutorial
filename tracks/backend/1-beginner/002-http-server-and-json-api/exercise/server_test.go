package exercise

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func do(t *testing.T, h http.Handler, method, path, body string) *httptest.ResponseRecorder {
	t.Helper()
	req := httptest.NewRequest(method, path, strings.NewReader(body))
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, req)
	return rec
}

func TestListEmptyIsArray(t *testing.T) {
	rec := do(t, NewServer(NewStore()), "GET", "/todos", "")
	if rec.Code != 200 || strings.TrimSpace(rec.Body.String()) != "[]" {
		t.Fatalf("GET /todos = %d %q, want 200 []", rec.Code, rec.Body.String())
	}
	if ct := rec.Header().Get("Content-Type"); ct != "application/json" {
		t.Fatalf("Content-Type = %q", ct)
	}
}

func TestCreateGetList(t *testing.T) {
	h := NewServer(NewStore())

	rec := do(t, h, "POST", "/todos", `{"title": "write lesson 003"}`)
	if rec.Code != http.StatusCreated {
		t.Fatalf("POST /todos = %d %s, want 201", rec.Code, rec.Body)
	}
	var created Todo
	if err := json.Unmarshal(rec.Body.Bytes(), &created); err != nil || created.ID != 1 || created.Title != "write lesson 003" {
		t.Fatalf("created = %+v (err %v)", created, err)
	}

	rec = do(t, h, "GET", "/todos/1", "")
	if rec.Code != 200 || !strings.Contains(rec.Body.String(), `"title":"write lesson 003"`) {
		t.Fatalf("GET /todos/1 = %d %s", rec.Code, rec.Body)
	}

	do(t, h, "POST", "/todos", `{"title": "second"}`)
	var list []Todo
	rec = do(t, h, "GET", "/todos", "")
	if err := json.Unmarshal(rec.Body.Bytes(), &list); err != nil || len(list) != 2 || list[1].ID != 2 {
		t.Fatalf("GET /todos = %s (err %v)", rec.Body, err)
	}
}

func TestCreateValidation(t *testing.T) {
	h := NewServer(NewStore())
	for _, body := range []string{`not json`, `{"title": "   "}`, `{}`} {
		if rec := do(t, h, "POST", "/todos", body); rec.Code != http.StatusBadRequest {
			t.Errorf("POST %q = %d, want 400", body, rec.Code)
		}
	}
}

func TestGetErrors(t *testing.T) {
	h := NewServer(NewStore())
	if rec := do(t, h, "GET", "/todos/42", ""); rec.Code != http.StatusNotFound {
		t.Errorf("missing id = %d, want 404", rec.Code)
	}
	if rec := do(t, h, "GET", "/todos/abc", ""); rec.Code != http.StatusBadRequest {
		t.Errorf("bad id = %d, want 400", rec.Code)
	}
}

func TestDelete(t *testing.T) {
	h := NewServer(NewStore())
	do(t, h, "POST", "/todos", `{"title": "temp"}`)
	if rec := do(t, h, "DELETE", "/todos/1", ""); rec.Code != http.StatusNoContent || rec.Body.Len() != 0 {
		t.Fatalf("DELETE = %d %q, want 204 with empty body", rec.Code, rec.Body.String())
	}
	if rec := do(t, h, "DELETE", "/todos/1", ""); rec.Code != http.StatusNotFound {
		t.Fatalf("second DELETE = %d, want 404", rec.Code)
	}
}

func TestWrongMethod(t *testing.T) {
	if rec := do(t, NewServer(NewStore()), "PUT", "/todos", ""); rec.Code != http.StatusMethodNotAllowed {
		t.Fatalf("PUT /todos = %d, want 405", rec.Code)
	}
}
