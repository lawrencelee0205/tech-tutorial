// Package solution: the pieces of gRPC's wire protocol you can build with the stdlib.
package solution

import (
	"encoding/binary"
	"errors"
	"fmt"
	"io"
	"net/http"
	"strconv"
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
func EncodeFrame(w io.Writer, msg []byte, compressed bool) error {
	var hdr [5]byte
	if compressed {
		hdr[0] = 1
	}
	binary.BigEndian.PutUint32(hdr[1:], uint32(len(msg)))
	if _, err := w.Write(hdr[:]); err != nil {
		return err
	}
	_, err := w.Write(msg)
	return err
}

// DecodeFrame reads one length-prefixed message from r.
//   - io.EOF (unwrapped) if r is empty: a clean end of stream.
//   - ErrBadFrame (wrapped) for a flag other than 0/1 or a truncated header or body.
//   - ErrFrameTooLarge (wrapped) if the length exceeds maxSize. Check this
//     BEFORE allocating, or one bad length makes you allocate 4 GiB.
func DecodeFrame(r io.Reader, maxSize uint32) (msg []byte, compressed bool, err error) {
	var hdr [5]byte
	if _, err := io.ReadFull(r, hdr[:]); err != nil {
		if err == io.EOF {
			return nil, false, io.EOF
		}
		return nil, false, fmt.Errorf("%w: header: %v", ErrBadFrame, err)
	}
	switch hdr[0] {
	case 0:
	case 1:
		compressed = true
	default:
		return nil, false, fmt.Errorf("%w: compressed flag %d", ErrBadFrame, hdr[0])
	}
	n := binary.BigEndian.Uint32(hdr[1:])
	if n > maxSize {
		return nil, false, fmt.Errorf("%w: %d bytes > max %d", ErrFrameTooLarge, n, maxSize)
	}
	msg = make([]byte, n)
	if _, err := io.ReadFull(r, msg); err != nil {
		return nil, false, fmt.Errorf("%w: body: %v", ErrBadFrame, err)
	}
	return msg, compressed, nil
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
	switch status {
	case http.StatusBadRequest:
		return Internal
	case http.StatusUnauthorized:
		return Unauthenticated
	case http.StatusForbidden:
		return PermissionDenied
	case http.StatusNotFound:
		return Unimplemented
	case http.StatusTooManyRequests, http.StatusBadGateway, http.StatusServiceUnavailable, http.StatusGatewayTimeout:
		return Unavailable
	default:
		return Unknown
	}
}

// ---- Deadline propagation ----
//
// A gRPC client sends its remaining deadline in the "grpc-timeout" header as at
// most 8 ASCII digits plus a unit: H (hour), M (minute), S (second),
// m (millisecond), u (microsecond), n (nanosecond). Example: "250m".

const maxTimeoutValue = 99_999_999 // 8 digits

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
func EncodeTimeout(d time.Duration) string {
	if d <= 0 {
		return "0n"
	}
	for _, u := range timeoutUnits {
		v := d / u.unit
		if d%u.unit != 0 {
			v++ // round up
		}
		if v <= maxTimeoutValue {
			return strconv.FormatInt(int64(v), 10) + string(u.suffix)
		}
	}
	return strconv.FormatInt(maxTimeoutValue, 10) + "H"
}

// ErrBadTimeout is returned (wrapped) by DecodeTimeout for malformed values.
var ErrBadTimeout = errors.New("bad grpc-timeout")

// DecodeTimeout parses a grpc-timeout value: 1 to 8 ASCII digits followed by
// one unit character.
func DecodeTimeout(s string) (time.Duration, error) {
	if len(s) < 2 || len(s) > 9 {
		return 0, fmt.Errorf("%w: %q", ErrBadTimeout, s)
	}
	digits, suffix := s[:len(s)-1], s[len(s)-1]
	for i := 0; i < len(digits); i++ {
		if digits[i] < '0' || digits[i] > '9' {
			return 0, fmt.Errorf("%w: %q", ErrBadTimeout, s)
		}
	}
	v, err := strconv.ParseInt(digits, 10, 64)
	if err != nil {
		return 0, fmt.Errorf("%w: %q", ErrBadTimeout, s)
	}
	for _, u := range timeoutUnits {
		if u.suffix == suffix {
			return time.Duration(v) * u.unit, nil
		}
	}
	return 0, fmt.Errorf("%w: unknown unit in %q", ErrBadTimeout, s)
}
