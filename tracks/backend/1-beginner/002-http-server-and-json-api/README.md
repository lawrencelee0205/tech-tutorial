# 002 · HTTP server and JSON API

> Track: `backend` · Level: beginner · Time: ~30 min

## Why it matters (2 min)
Go's standard library is good enough to run production HTTP services with no framework. Building one by hand shows you what frameworks do for you: routing, decoding, status codes, validation. Getting the API contract right (status codes, error shapes, empty lists vs `null`) is a design decision your clients will live with for years.

## Core concepts (8–10 min)

**Handlers.** Anything with `ServeHTTP(w http.ResponseWriter, r *http.Request)`. Usually written as a function:

```go
mux := http.NewServeMux()
mux.HandleFunc("GET /todos/{id}", func(w http.ResponseWriter, r *http.Request) {
    id := r.PathValue("id")          // Go 1.22+: method and path parameters in the pattern
    ...
})
http.ListenAndServe(":8080", mux)
```

Since Go 1.22 the mux matches methods and wildcards itself, and returns **405 Method Not Allowed** for a known path with the wrong method.

**JSON in and out.**

```go
var in struct{ Title string `json:"title"` }
if err := json.NewDecoder(r.Body).Decode(&in); err != nil { /* 400 */ }

w.Header().Set("Content-Type", "application/json")   // headers first
w.WriteHeader(http.StatusCreated)                     // then status
json.NewEncoder(w).Encode(todo)                       // then body
```

Order matters: once you write the body, the status and headers are locked.

**Status codes clients rely on:**

| Code | When |
|---|---|
| 200 OK | successful read |
| 201 Created | successful create; return the new resource |
| 204 No Content | success with no body (delete) |
| 400 Bad Request | client sent invalid input |
| 404 Not Found | resource doesn't exist |
| 405 Method Not Allowed | wrong verb for this path |
| 500 | *our* bug; never for bad input |

**Contract details that bite:**
- An empty list should be `[]`, not `null`. A `nil` slice encodes as `null`, so use `make([]T, 0)`.
- Use one consistent error shape, e.g. `{"error": "title is required"}`.
- Limit body size with `http.MaxBytesReader` so one client can't send you 10 GB.

**Testing handlers** needs no running server: `httptest.NewRecorder()` captures the response, and `httptest.NewRequest` builds the request.

## Hands-on (10–15 min)
In `exercise/server.go` the store and the `writeJSON`/`writeError` helpers are done. Register the four routes in `NewServer`:

```
GET    /todos       -> 200, JSON array (empty array, not null)
POST   /todos       -> 201, created todo; 400 on bad JSON or empty title
GET    /todos/{id}  -> 200, todo; 400 on a non-numeric id; 404 if missing
DELETE /todos/{id}  -> 204, no body; 404 if missing
```

```bash
cd tracks/backend
go test ./1-beginner/002-http-server-and-json-api/exercise/
```

Bonus: add a `main.go` that calls `http.ListenAndServe(":8080", NewServer(NewStore()))` and try it with `curl -i`.

## Check yourself
1. A client POSTs a todo with an empty title and gets 500. What's wrong with that?
2. Why does `GET /todos` with no todos return `[]` instead of `null`?
3. The handlers share one `Store`. Why does it need a mutex?

<details>
<summary>Answers</summary>

1. 500 means "server bug" and pages on-call; bad input is the client's fault and should be a 400 with a helpful message. Wrong codes also break client retry logic, which often retries 5xx.
2. Clients in typed languages (TypeScript, Swift, Kotlin) iterate the result; `null` crashes them or forces null checks everywhere.
3. `net/http` runs each request in its own goroutine, so handlers run concurrently and a plain map would race.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (handlers and routing, JSON in and out, status codes, API contract details, testing handlers, timeouts and shutdown), each with a drill
- [net/http routing enhancements (Go 1.22)](https://go.dev/blog/routing-enhancements)

## Next
→ [003 · Testing in Go](../003-testing-in-go/)
