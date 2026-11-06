// Package exercise: the pieces of gRPC's wire protocol you can build with the stdlib.
package exercise

import (
	"errors"
	"io"
	"net/http"
	"time"
)

// ---- Message framing ----
//
// Every gRPC message on an HTTP/2 stream is a "length-prefixed message":
//
//	| 1 byte: compressed flag (0 or 1) | 4 bytes: length, big-endian | length bytes: protobuf payload |

var (
	ErrBadFrame      = errors.New("bad grpc frame")
	ErrFrameTooLarge = errors.New("grpc frame too large")
)

// EncodeFrame writes msg to w as one length-prefixed message.
// Hint: var hdr [5]byte; binary.BigEndian.PutUint32(hdr[1:], uint32(len(msg))).
func EncodeFrame(w io.Writer, msg []byte, compressed bool) error {
	// TODO
	return nil
}

// DecodeFrame reads one length-prefixed message from r.
//   - io.EOF (unwrapped) if r is empty: a clean end of stream.
//   - ErrBadFrame (wrapped) for a flag other than 0/1 or a truncated header or body.
//   - ErrFrameTooLarge (wrapped) if the length exceeds maxSize. Check this
//     BEFORE allocating, or one bad length makes you allocate 4 GiB.
//
// Hint: io.ReadFull returns io.EOF if it read nothing and io.ErrUnexpectedEOF
// if it read part of the buffer. Wrap with fmt.Errorf("%w: ...", ErrBadFrame).
func DecodeFrame(r io.Reader, maxSize uint32) (msg []byte, compressed bool, err error) {
	// TODO
	return nil, false, nil
}

// ---- Status codes ----

// Code is a gRPC status code (same numbering as google.golang.org/grpc/codes).
type Code int

const (
	OK Code = iota
	Canceled
	Unknown
	InvalidArgument
	DeadlineExceeded
	NotFound
	AlreadyExists
	PermissionDenied
	ResourceExhausted
	FailedPrecondition
	Aborted
	OutOfRange
	Unimplemented
	Internal
	Unavailable
	DataLoss
	Unauthenticated
)

// HTTPStatusFromCode maps a gRPC code to an HTTP status, as gRPC-Gateway does
// when it exposes a gRPC service as REST. (Given: read it as a reference table.)
func HTTPStatusFromCode(c Code) int {
	switch c {
	case OK:
		return http.StatusOK
	case Canceled:
		return 499 // "client closed request" (nginx convention)
	case InvalidArgument, FailedPrecondition, OutOfRange:
		return http.StatusBadRequest
	case DeadlineExceeded:
		return http.StatusGatewayTimeout
	case NotFound:
		return http.StatusNotFound
	case AlreadyExists, Aborted:
		return http.StatusConflict
	case PermissionDenied:
		return http.StatusForbidden
	case Unauthenticated:
		return http.StatusUnauthorized
	case ResourceExhausted:
		return http.StatusTooManyRequests
	case Unimplemented:
		return http.StatusNotImplemented
	case Unavailable:
		return http.StatusServiceUnavailable
	default: // Unknown, Internal, DataLoss
		return http.StatusInternalServerError
	}
}

// CodeFromHTTPStatus is the mapping the gRPC spec defines for a client that gets
// an HTTP response WITHOUT a grpc-status (e.g. a proxy or load balancer answered):
//
//	400 -> Internal, 401 -> Unauthenticated, 403 -> PermissionDenied,
//	404 -> Unimplemented, 429, 502, 503, 504 -> Unavailable, anything else -> Unknown.
func CodeFromHTTPStatus(status int) Code {
	// TODO
	return OK
}

// ---- Deadline propagation ----
//
// A gRPC client sends its remaining deadline in the "grpc-timeout" header as at
// most 8 ASCII digits plus a unit: H (hour), M (minute), S (second),
// m (millisecond), u (microsecond), n (nanosecond). Example: "250m".

const maxTimeoutValue = 99_999_999 // 8 digits

// timeoutUnits is given, finest first.
var timeoutUnits = []struct {
	unit   time.Duration
	suffix byte
}{
	{time.Nanosecond, 'n'},
	{time.Microsecond, 'u'},
	{time.Millisecond, 'm'},
	{time.Second, 'S'},
	{time.Minute, 'M'},
	{time.Hour, 'H'},
}

// EncodeTimeout formats d for the grpc-timeout header using the finest unit
// whose value fits in 8 digits, rounding UP (never give the server less time
// than we have). d <= 0 encodes as "0n".
// Hint: for each unit, v := d / unit, plus 1 if d % unit != 0; first v <= maxTimeoutValue wins.
func EncodeTimeout(d time.Duration) string {
	// TODO
	return ""
}

// ErrBadTimeout is returned (wrapped) by DecodeTimeout for malformed values.
var ErrBadTimeout = errors.New("bad grpc-timeout")

// DecodeTimeout parses a grpc-timeout value: 1 to 8 ASCII digits followed by
// one unit character.
// Hint: check the length and that every digit is '0'..'9' yourself
// (strconv.ParseInt alone would accept "-1"), then look the unit up in timeoutUnits.
func DecodeTimeout(s string) (time.Duration, error) {
	// TODO
	return 0, nil
}
