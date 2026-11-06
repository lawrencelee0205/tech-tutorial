package exercise

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"net/http/httptest"
	"strings"
	"testing"
)

// internalErr looks like a real infrastructure error: useful in logs, never for clients.
var internalErr = errors.New("dial tcp 10.0.0.5:5432: connection refused")

func TestHTTPStatusAndPublicMessage(t *testing.T) {
	tests := []struct {
		name       string
		err        error
		wantStatus int
		wantMsg    string
	}{
		{"nil", nil, 200, ""},
		{"validation, wrapped", fmt.Errorf("create user: %w", &ValidationError{Field: "email", Reason: "must contain @"}), 400, "email: must contain @"},
		{"not found, wrapped twice", fmt.Errorf("get profile: %w", fmt.Errorf("user 7: %w", ErrNotFound)), 404, "not found"},
		{"deadline", fmt.Errorf("call billing: %w", context.DeadlineExceeded), 504, "upstream timeout"},
		{"internal", fmt.Errorf("query users: %w", internalErr), 500, "internal error"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if got := HTTPStatus(tt.err); got != tt.wantStatus {
				t.Errorf("HTTPStatus(%v) = %d, want %d", tt.err, got, tt.wantStatus)
			}
			if got := PublicMessage(tt.err); got != tt.wantMsg {
				t.Errorf("PublicMessage(%v) = %q, want %q", tt.err, got, tt.wantMsg)
			}
		})
	}
}

func TestErrorsAsExtractsFields(t *testing.T) {
	err := fmt.Errorf("handler: %w", &ValidationError{Field: "age", Reason: "must be positive"})
	var ve *ValidationError
	if !errors.As(err, &ve) || ve.Field != "age" {
		t.Fatalf("errors.As did not find the ValidationError in %v", err)
	}
}

func TestRequestIDContext(t *testing.T) {
	if id := RequestID(context.Background()); id != "" {
		t.Fatalf("RequestID(empty ctx) = %q, want \"\"", id)
	}
	ctx := WithRequestID(context.Background(), "req-1")
	if id := RequestID(ctx); id != "req-1" {
		t.Fatalf("RequestID = %q, want req-1", id)
	}
}

// decodeLog parses exactly one JSON log line.
func decodeLog(t *testing.T, buf *bytes.Buffer) map[string]any {
	t.Helper()
	var entry map[string]any
	if err := json.Unmarshal(buf.Bytes(), &entry); err != nil {
		t.Fatalf("want exactly one JSON log line, got %q (%v)", buf.String(), err)
	}
	return entry
}

func TestLoggerFromAddsRequestID(t *testing.T) {
	var buf bytes.Buffer
	base := slog.New(slog.NewJSONHandler(&buf, nil))

	LoggerFrom(WithRequestID(context.Background(), "req-9"), base).Info("hello")
	if got := decodeLog(t, &buf)["request_id"]; got != "req-9" {
		t.Fatalf("request_id = %v, want req-9", got)
	}

	buf.Reset()
	LoggerFrom(context.Background(), base).Info("hello")
	if _, ok := decodeLog(t, &buf)["request_id"]; ok {
		t.Fatal("request_id should be absent when the context has none")
	}
}

func TestWriteErrorInternal(t *testing.T) {
	var buf bytes.Buffer
	logger := slog.New(slog.NewJSONHandler(&buf, nil))
	ctx := WithRequestID(context.Background(), "req-123")
	rec := httptest.NewRecorder()

	WriteError(ctx, logger, rec, fmt.Errorf("query users: %w", internalErr))

	if rec.Code != 500 {
		t.Fatalf("status = %d, want 500", rec.Code)
	}
	var body map[string]string
	if err := json.Unmarshal(rec.Body.Bytes(), &body); err != nil || body["error"] != "internal error" {
		t.Fatalf("body = %q, want {\"error\":\"internal error\"}", rec.Body.String())
	}
	if strings.Contains(rec.Body.String(), "10.0.0.5") {
		t.Fatal("response leaks internal details")
	}

	entry := decodeLog(t, &buf)
	checks := map[string]any{"level": "ERROR", "msg": "request failed", "request_id": "req-123", "status": float64(500)}
	for k, want := range checks {
		if entry[k] != want {
			t.Errorf("log %s = %v, want %v", k, entry[k], want)
		}
	}
	if msg, _ := entry["error"].(string); !strings.Contains(msg, "10.0.0.5") {
		t.Errorf("log error = %q, want the full internal error", msg)
	}
}

func TestWriteErrorValidationIsWarn(t *testing.T) {
	var buf bytes.Buffer
	logger := slog.New(slog.NewJSONHandler(&buf, nil))
	rec := httptest.NewRecorder()

	WriteError(context.Background(), logger, rec, &ValidationError{Field: "email", Reason: "must contain @"})

	if rec.Code != 400 || !strings.Contains(rec.Body.String(), "email: must contain @") {
		t.Fatalf("response = %d %q", rec.Code, rec.Body.String())
	}
	if entry := decodeLog(t, &buf); entry["level"] != "WARN" {
		t.Fatalf("level = %v, want WARN (4xx is not our bug)", entry["level"])
	}
}
