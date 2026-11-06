package exercise

import (
	"bytes"
	"errors"
	"io"
	"testing"
	"time"
)

func TestEncodeFrameBytes(t *testing.T) {
	var buf bytes.Buffer
	if err := EncodeFrame(&buf, []byte("hi"), false); err != nil {
		t.Fatal(err)
	}
	if err := EncodeFrame(&buf, nil, true); err != nil {
		t.Fatal(err)
	}
	want := []byte{0, 0, 0, 0, 2, 'h', 'i', 1, 0, 0, 0, 0}
	if !bytes.Equal(buf.Bytes(), want) {
		t.Fatalf("frames = %v, want %v", buf.Bytes(), want)
	}
}

func TestFrameRoundTrip(t *testing.T) {
	var buf bytes.Buffer
	big := bytes.Repeat([]byte("x"), 70_000) // length needs more than 2 bytes
	_ = EncodeFrame(&buf, []byte("first"), false)
	_ = EncodeFrame(&buf, big, true)

	msg, compressed, err := DecodeFrame(&buf, 1<<20)
	if err != nil || string(msg) != "first" || compressed {
		t.Fatalf("frame 1 = %q, %v, %v", msg, compressed, err)
	}
	msg, compressed, err = DecodeFrame(&buf, 1<<20)
	if err != nil || !bytes.Equal(msg, big) || !compressed {
		t.Fatalf("frame 2: len %d, compressed %v, err %v", len(msg), compressed, err)
	}
	if _, _, err := DecodeFrame(&buf, 1<<20); err != io.EOF {
		t.Fatalf("after the last frame err = %v, want io.EOF", err)
	}
}

func TestDecodeFrameErrors(t *testing.T) {
	tests := []struct {
		name  string
		input []byte
		want  error
	}{
		{"truncated header", []byte{0, 0, 0}, ErrBadFrame},
		{"truncated body", []byte{0, 0, 0, 0, 5, 'a', 'b'}, ErrBadFrame},
		{"bad flag", []byte{7, 0, 0, 0, 0}, ErrBadFrame},
		{"too large", []byte{0, 0xFF, 0xFF, 0xFF, 0xFF}, ErrFrameTooLarge},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			_, _, err := DecodeFrame(bytes.NewReader(tt.input), 4<<20)
			if !errors.Is(err, tt.want) {
				t.Fatalf("err = %v, want %v", err, tt.want)
			}
		})
	}
}

func TestCodeFromHTTPStatus(t *testing.T) {
	tests := map[int]Code{
		400: Internal,
		401: Unauthenticated,
		403: PermissionDenied,
		404: Unimplemented,
		429: Unavailable,
		502: Unavailable,
		503: Unavailable,
		504: Unavailable,
		500: Unknown,
		418: Unknown,
	}
	for status, want := range tests {
		if got := CodeFromHTTPStatus(status); got != want {
			t.Errorf("CodeFromHTTPStatus(%d) = %d, want %d", status, got, want)
		}
	}
}

func TestEncodeTimeout(t *testing.T) {
	tests := []struct {
		d    time.Duration
		want string
	}{
		{0, "0n"},
		{-time.Second, "0n"},
		{1500 * time.Nanosecond, "1500n"},
		{50 * time.Millisecond, "50000000n"},
		{time.Second, "1000000u"},
		{time.Second + time.Nanosecond, "1000001u"}, // rounds up
		{2 * time.Hour, "7200000m"},
	}
	for _, tt := range tests {
		if got := EncodeTimeout(tt.d); got != tt.want {
			t.Errorf("EncodeTimeout(%v) = %q, want %q", tt.d, got, tt.want)
		}
	}
}

func TestDecodeTimeout(t *testing.T) {
	good := map[string]time.Duration{
		"250m":      250 * time.Millisecond,
		"1S":        time.Second,
		"3M":        3 * time.Minute,
		"2H":        2 * time.Hour,
		"99999999n": 99999999 * time.Nanosecond,
		"7u":        7 * time.Microsecond,
	}
	for in, want := range good {
		if got, err := DecodeTimeout(in); err != nil || got != want {
			t.Errorf("DecodeTimeout(%q) = %v, %v; want %v", in, got, err, want)
		}
	}
	for _, in := range []string{"", "S", "10", "10x", "-1S", "1.5S", "123456789S"} {
		if _, err := DecodeTimeout(in); !errors.Is(err, ErrBadTimeout) {
			t.Errorf("DecodeTimeout(%q) err = %v, want ErrBadTimeout", in, err)
		}
	}
}

func TestTimeoutRoundTripNeverShrinks(t *testing.T) {
	for _, d := range []time.Duration{time.Nanosecond, 333 * time.Millisecond, 90 * time.Second, 36 * time.Hour} {
		got, err := DecodeTimeout(EncodeTimeout(d))
		if err != nil || got < d {
			t.Errorf("round trip of %v = %v, %v; must be >= the original", d, got, err)
		}
	}
}
