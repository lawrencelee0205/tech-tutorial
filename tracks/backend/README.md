# Backend track (Go)

**Goal:** go deeper than CRUD: concurrency, resilience, performance, observability, then authentication, authorization and web security (lessons 013–018, following [roadmap.sh/backend](https://roadmap.sh/backend)). Go is a good vehicle because it makes these things explicit.

Coming from another backend language, the first two lessons focus on what's *different* in Go rather than re-teaching programming.

## Setup

Install Go 1.24+ ([go.dev/dl](https://go.dev/dl/)), then:

```bash
cd tracks/backend
go version
```

No third-party modules are needed: every lesson is stdlib-only. Lessons 008 (gRPC), 011 (OpenTelemetry), 013 (password hashing), 015 (JWT) and 017 (OAuth/OIDC) point to the real libraries as an optional next step. Lesson 013 uses `crypto/pbkdf2`, which is why the track needs Go 1.24.

## Running a lesson

Each lesson has an `exercise` package and a `solution` package with the same tests.

```bash
go test ./1-beginner/001-go-for-backend-engineers/exercise/   # your exercise
go test ./1-beginner/001-go-for-backend-engineers/solution/   # the reference solution
```

## Lessons
See the Backend section of [ROADMAP.md](../../ROADMAP.md#backend-go).
