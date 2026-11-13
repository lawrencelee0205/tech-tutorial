# 008 · Deep dive: gRPC basics

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/` you can check with `go test -race`.

Contents:
1. [The `.proto` contract and evolving it](#1-the-proto-contract-and-evolving-it)
2. [Protobuf encoding: keys, varints and wire types](#2-protobuf-encoding-keys-varints-and-wire-types)
3. [On the wire: HTTP/2, framing and trailers](#3-on-the-wire-http2-framing-and-trailers)
4. [The four call types](#4-the-four-call-types)
5. [Status codes](#5-status-codes)
6. [Deadlines and propagation](#6-deadlines-and-propagation)
7. [gRPC vs REST](#7-grpc-vs-rest)

---

## 1. The `.proto` contract and evolving it

### What the contract really is
A `.proto` file declares messages (data) and services (methods). The generator turns it into structs plus client and server stubs. The part that matters on the wire is small: **each field is identified by its number and its type**. Field names exist for your source code and for the JSON mapping, not for the binary format.

That one fact drives every compatibility rule. Old and new code talk to each other safely as long as a given number always means the same thing.

### Field numbers
- Valid numbers are 1 to 536,870,911 (2^29 − 1).
- 19000 to 19999 are reserved for the protobuf implementation; `protoc` rejects them.
- 1 to 15 encode in a one-byte key, 16 to 2047 in two bytes (section 2). Give the small numbers to fields that are set on almost every message.

### Evolution rules

| Change | Safe? | Why |
|---|---|---|
| Add a field with a new number | yes | Old readers skip it (and keep it as an *unknown field*); new readers see the default value in old messages |
| Delete a field | yes, if you `reserved` its number **and** name | Otherwise someone later reuses the number with a different meaning, and old data decodes as garbage |
| Rename a field | wire-safe | Breaks the JSON mapping (it uses names) and every caller's source code |
| Change a field's number | no | It is a delete plus an add: old and new code no longer see the same field |
| Change a field's type | usually no | Exceptions: `int32`, `uint32`, `int64`, `uint64` and `bool` are wire-compatible with each other (values may be truncated); `string` and `bytes` are compatible if the bytes are valid UTF-8 |
| Add an enum value | yes | proto3 enums are open: unknown values are kept as numbers |

```proto
message Order {
  reserved 3, 7 to 9;
  reserved "coupon_code";      // reserve the name too, for JSON and text formats
  string id = 1;
  int64 amount_cents = 2;
  OrderStatus status = 4;
}

enum OrderStatus {
  ORDER_STATUS_UNSPECIFIED = 0;  // proto3: the first value must be 0; make it mean "not set"
  ORDER_STATUS_PAID = 1;
  ORDER_STATUS_SHIPPED = 2;
}
```

### Presence: "zero" vs "not set"
In proto3 a plain scalar field (`int64 amount_cents = 2;`) whose value is the default (`0`, `""`, `false`) is not written to the wire at all. The reader can't tell "set to 0" from "never set". When that difference matters (a PATCH-style update, "discount is 0" vs "no discount given"), declare it `optional int64 amount_cents = 2;`, which generates a has-check, or use a wrapper message.

### Versioning
Breaking changes go into a new package (`orders.v2`) served side by side with `v1` until clients move. Inside a version, only make the safe changes above. Tools such as [`buf breaking`](https://buf.build/docs/breaking/) check a diff of your `.proto` files against these rules in CI.

**Drill:** next to `ErrBadFrame`, add `ErrBadFieldNumber` and `func CheckFieldNumber(n int) error` that returns it (wrapped) for numbers outside 1..536870911 or inside 19000..19999. Write a table test covering `-1`, `0`, `1`, `15`, `16`, `18999`, `19000`, `19999`, `20000`, `536870911` and `536870912`.

---

## 2. Protobuf encoding: keys, varints and wire types

The lesson frames *opaque* protobuf bytes. This section opens them up.

### A message is a list of (key, value) pairs
Each field is written as a **key** followed by a value. The key packs the field number and a 3-bit **wire type**:

```
key = (field_number << 3) | wire_type
```

| Wire type | ID | Used for | Value layout |
|---|---|---|---|
| VARINT | 0 | `int32`, `int64`, `uint32`, `uint64`, `sint32`, `sint64`, `bool`, enums | varint |
| I64 | 1 | `fixed64`, `sfixed64`, `double` | 8 bytes, little-endian |
| LEN | 2 | `string`, `bytes`, embedded messages, packed repeated fields | varint length, then that many bytes |
| SGROUP / EGROUP | 3 / 4 | groups (deprecated) | |
| I32 | 5 | `fixed32`, `sfixed32`, `float` | 4 bytes, little-endian |

The wire type tells a reader how many bytes to skip for a field it doesn't know. That is how old code survives new fields.

### Varints
A varint stores 7 bits per byte, least significant group first. The top bit of each byte says "more bytes follow".

```go
func appendVarint(b []byte, v uint64) []byte {
	for v >= 0x80 {
		b = append(b, byte(v)|0x80) // low 7 bits, continuation bit set
		v >>= 7
	}
	return append(b, byte(v))
}
```

`150` becomes `0x96 0x01`: the low 7 bits are `0x16`, plus the continuation bit gives `0x96`; the remaining `1` goes in the next byte. The standard library already has this as `binary.AppendUvarint` and `binary.Uvarint` (package `encoding/binary`, same format).

Note that varints are little-endian groups, while the gRPC frame length from the lesson is a fixed 4-byte **big-endian** integer. Two different layers, two different conventions.

### A worked example
`Order{id: "A1", amount_cents: 1500}`:

```
0A          key: field 1, wire type 2 (LEN)    (1<<3 | 2 = 0x0A)
02          length 2
41 31       "A1"
10          key: field 2, wire type 0 (VARINT) (2<<3 | 0 = 0x10)
DC 0B       1500 as a varint
```

Seven bytes. The same data as JSON (`{"id":"A1","amount_cents":1500}`) is 31 bytes, and has to be parsed character by character.

### Gotchas
- **Negative `int32`/`int64` always take 10 bytes**, because they are sign-extended to 64 bits before varint encoding. If a field is often negative, use `sint32`/`sint64`, which use **ZigZag** encoding (`0→0, -1→1, 1→2, -2→3, …`) so small magnitudes stay small.
- **Field order is not guaranteed** and the same field may appear twice (for a scalar, the last one wins). Never compare serialized bytes to check whether two messages are equal.
- **Defaults are not sent** (section 1), so an all-default message encodes to zero bytes. That's a valid frame: `EncodeFrame(w, nil, false)` writes just the 5-byte header.

**Drill:** add `func AppendStringField(b []byte, field int, s string) []byte` and `func AppendVarintField(b []byte, field int, v uint64) []byte` using `binary.AppendUvarint`. Test that encoding `Order{id: "A1", amount_cents: 1500}` gives exactly the 7 bytes above. Then pass that payload to `EncodeFrame` and check the whole frame is `00 00 00 00 07` followed by the same 7 bytes.

---

## 3. On the wire: HTTP/2, framing and trailers

### One RPC, one HTTP/2 stream
A unary call looks like this (HTTP/2 frames, simplified):

```
→ HEADERS   :method POST
            :scheme https
            :path /orders.v1.OrderService/GetOrder
            :authority orders.internal
            content-type application/grpc+proto
            te trailers
            grpc-timeout 250m
            x-request-id 7f3c9a          (custom metadata)
→ DATA      00 00 00 00 04  0A 02 34 32  (EncodeFrame of GetOrderRequest{id: "42"}), END_STREAM

← HEADERS   :status 200
            content-type application/grpc+proto
← DATA      00 00 00 00 ..  <Order bytes>
← HEADERS   grpc-status 0                (trailers), END_STREAM
```

Things to notice:
- **The method is the path**: `/<package>.<Service>/<Method>`. That's why a router or proxy that doesn't know the path answers 404, and the client maps it to `Unimplemented` (`CodeFromHTTPStatus`).
- **HTTP `:status` is 200 even when the RPC fails.** The real result is `grpc-status` in the trailers, with an optional `grpc-message` (percent-encoded). An error with no response message can be sent as a single HEADERS frame holding both (a "Trailers-Only" response).
- **Trailers are required.** Proxies or HTTP libraries that drop trailers break gRPC. Browsers can't read them from `fetch`, which is why browsers need gRPC-Web (section 7).

### Framing details
- The 1-byte flag says whether *this* message is compressed. The algorithm comes from the `grpc-encoding` header (e.g. `gzip`). One stream can mix compressed and uncompressed messages.
- One DATA frame doesn't have to hold one gRPC message. A message can be split across DATA frames and several messages can share one. The length prefix is what delimits messages, which is why `DecodeFrame` uses `io.ReadFull` instead of a single `Read`.
- The 4-byte length allows up to 4 GiB, but servers enforce a much smaller limit: grpc-go rejects received messages over 4 MB by default with `ResourceExhausted`. That is the `maxSize` argument of `DecodeFrame`.

### Metadata
Custom headers are called metadata. Keys are lowercase ASCII. Keys ending in `-bin` carry binary values, base64-encoded on the wire. Keys starting with `grpc-` are reserved for the protocol itself.

### Gotcha: long-lived connections and load balancing
HTTP/2 multiplexes every RPC from a client over one long-lived TCP connection. A layer-4 (TCP) load balancer balances *connections*, so all of that client's RPCs land on one backend, and new backends get no traffic until clients reconnect. Use a layer-7 proxy that understands HTTP/2 (Envoy, for example) or client-side load balancing.

**Drill:** add a test that encodes three frames into a `bytes.Buffer` with `EncodeFrame`, then decodes them through `iotest.OneByteReader(&buf)` (package `testing/iotest`), which returns at most one byte per `Read`. It should pass unchanged. Then temporarily replace the `io.ReadFull` call for the body in your `DecodeFrame` with a single `r.Read(msg)` and watch it fail. That is the bug short reads cause in real network code.

---

## 4. The four call types

| Kind | `.proto` | Shape | Typical use |
|---|---|---|---|
| Unary | `rpc Get(Req) returns (Resp);` | 1 request, 1 response | most CRUD calls |
| Server streaming | `rpc Watch(Req) returns (stream Event);` | 1 request, N responses | change feeds, large result sets, progress updates |
| Client streaming | `rpc Upload(stream Chunk) returns (Summary);` | N requests, 1 response | uploads, batching metrics or logs |
| Bidirectional | `rpc Chat(stream Msg) returns (stream Msg);` | N and M, independent | chat, interactive sessions, sync protocols |

### Mechanics
All four use the same HTTP/2 stream and the same framing. A stream is just several length-prefixed messages in a row:
- The sender closes its side by setting `END_STREAM` on its last HTTP/2 frame. On the other end, `Recv` returns `io.EOF`. That's the same clean-end signal `DecodeFrame` returns on an empty reader.
- The server ends the RPC by sending trailers with `grpc-status`. Until then, a client stream is still open even if the client stopped sending.
- Messages are **ordered within one stream**. There is no ordering between different streams.
- **Backpressure comes for free** from HTTP/2 flow control: if the receiver stops reading, the sender's flow-control window fills up and `Send` eventually blocks.

### Concurrency rule (grpc-go)
On one stream, one goroutine may call `Send` while another calls `Recv`. It is **not** safe to call `Send` from two goroutines at once, or `Recv` from two goroutines at once. Funnel writes through one goroutine (or a mutex).

### Gotchas
- **Deadlines cover the whole stream.** A watch stream with a 5 s deadline dies after 5 s. Long-lived streams usually use no deadline or a long one, plus keepalives, and the client reconnects with a resume token ("send me events after offset 1234").
- **Streams don't retry transparently.** Once messages have flowed, a broken stream is the application's problem: reconnect, resume, and tolerate duplicates.
- **Streams pin load.** A stream stays on the backend it started on, which makes the load-balancing issue from section 3 worse. Some services close long streams periodically to rebalance.
- **Streaming vs pagination.** A server stream is simpler for "send me everything", but pagination survives restarts and works over REST. Pick streaming when the data is genuinely continuous or the client wants results as they're produced.

**Drill:** add `func ReadStream(r io.Reader, maxSize uint32, handle func(msg []byte) error) (int, error)` that calls `DecodeFrame` in a loop, hands each message to `handle`, returns the count and a nil error on a clean `io.EOF`, and stops on the first other error. Test it with `pr, pw := io.Pipe()`: a goroutine writes three frames with `EncodeFrame` and then calls `pw.Close()`; the test expects 3 messages and no error. Add a second test where the writer calls `pw.CloseWithError(errors.New("reset"))` after one frame, and check the error `errors.Is` `ErrBadFrame`: a peer dying mid-stream must not look like a clean end.

---

## 5. Status codes

### All 17

| # | Code | Meaning | Retry? |
|---|---|---|---|
| 0 | `OK` | success | |
| 1 | `Canceled` | the caller cancelled (usually the client) | no, nobody is waiting |
| 2 | `Unknown` | unknown error; also what a plain Go `error` from a grpc-go handler becomes | no |
| 3 | `InvalidArgument` | bad input, whatever the system state | no |
| 4 | `DeadlineExceeded` | ran out of time; **the operation may have completed** | only if idempotent and time is left |
| 5 | `NotFound` | entity doesn't exist | no |
| 6 | `AlreadyExists` | entity already exists | no |
| 7 | `PermissionDenied` | authenticated, but not allowed | no |
| 8 | `ResourceExhausted` | quota or rate limit hit, or a message over the size limit | quota: with backoff; size: no |
| 9 | `FailedPrecondition` | system not in the required state ("directory not empty") | no, until the state is fixed |
| 10 | `Aborted` | concurrency conflict (transaction aborted) | yes, but at a higher level: re-read, then retry the whole read-modify-write |
| 11 | `OutOfRange` | past the valid range (reading past the end) | no |
| 12 | `Unimplemented` | method not implemented or not supported here | no |
| 13 | `Internal` | an invariant broke; a bug | no |
| 14 | `Unavailable` | transient: server down, connection failed | **yes**, with backoff |
| 15 | `DataLoss` | unrecoverable data loss or corruption | no |
| 16 | `Unauthenticated` | missing or invalid credentials | not as-is; refresh credentials first |

### Picking the right one
- `InvalidArgument` vs `FailedPrecondition`: would the same request succeed if the *system* were in a different state? Then it's `FailedPrecondition`.
- `FailedPrecondition` vs `Aborted` vs `Unavailable`: retry nothing / retry the whole transaction / retry this call.
- `NotFound` vs `PermissionDenied`: if revealing that a resource exists is itself a leak, return `NotFound` for both.

### Don't forward codes blindly
If your handler calls a downstream service and gets `InvalidArgument`, that usually means *your* code built a bad request: a bug in you, so `Internal` for your caller. If you pass it through, your client will think *its* input was wrong. Translate downstream codes at each service boundary.

### Lossy mappings
`HTTPStatusFromCode` and `CodeFromHTTPStatus` are not inverses. `NotFound` becomes 404 through gRPC-Gateway, but a bare 404 from a proxy becomes `Unimplemented`. Several codes collapse into 400 or 500. Neither direction can be undone, which is why gRPC carries its own code in `grpc-status` instead of reusing HTTP's.

### With real gRPC (optional, needs `google.golang.org/grpc`)
```go
import (
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/status"
)

// server: return a status error, not a plain error (which arrives as Unknown)
return nil, status.Errorf(codes.NotFound, "order %q not found", req.GetId())

// client: read the code back
if status.Code(err) == codes.Unavailable { /* safe to retry */ }
```
Richer error data (which field was invalid, retry delay) travels as `google.rpc.Status` details in the `grpc-status-details-bin` trailer.

**Drill:** add `func Retryable(c Code) bool` that returns true only for `Unavailable`. Write a test that loops over every code from `OK` to `Unauthenticated` and checks the result against a table. Then add a test showing the HTTP mapping is lossy: for `NotFound`, assert that `CodeFromHTTPStatus(HTTPStatusFromCode(NotFound))` is `Unimplemented`, not `NotFound`. Find two more codes that don't survive the round trip and add them.

---

## 6. Deadlines and propagation

### Relative on the wire, absolute in memory
`grpc-timeout` carries a *duration*, not a timestamp, so client and server clocks don't need to agree. Each hop converts it back into an absolute deadline on its own clock (`context.WithTimeout`). Network transit time isn't subtracted, so each server's deadline is slightly later than the real one. That's one reason to keep a small reserve on each hop.

### What happens at each hop
1. The client sets a deadline on `ctx`. The gRPC library encodes the remaining time with something like `EncodeTimeout(time.Until(deadline))`.
2. The server decodes it (`DecodeTimeout`) and builds the handler's `ctx` with that deadline.
3. The handler passes `ctx` to every downstream call, which repeats step 1 with *less* remaining time.

A stdlib version of step 2:

```go
func withGRPCTimeout(r *http.Request) (context.Context, context.CancelFunc, error) {
	h := r.Header.Get("grpc-timeout")
	if h == "" {
		return context.WithCancel(r.Context()) // no deadline was sent
	}
	d, err := DecodeTimeout(h)
	if err != nil {
		return nil, nil, err
	}
	ctx, cancel := context.WithTimeout(r.Context(), d)
	return ctx, cancel, nil
}
```

### Gotchas
- **No default deadline.** A grpc-go call made with `context.Background()` waits as long as it takes. Always set one at the edge.
- **`context.Background()` inside a handler cuts the chain.** Downstream calls lose both the deadline and cancellation. Pass the incoming `ctx` through. If work must outlive the request (an audit write after replying), use `context.WithoutCancel(ctx)` (Go 1.21+) and give it its own timeout.
- **A client `DeadlineExceeded` doesn't stop the server.** The server's `ctx` is cancelled, but only code that checks `ctx.Err()` or selects on `ctx.Done()` actually stops. Check before expensive steps.
- **Don't hard-code a downstream timeout longer than what's left.** `context.WithTimeout(ctx, 5*time.Second)` on a `ctx` with 200 ms left still gives 200 ms (the earlier deadline wins), but logging "5 s timeout" will mislead whoever debugs it.
- **Fail fast when the budget is gone.** If less time is left than the downstream call normally takes, return `DeadlineExceeded` right away instead of sending work that will be thrown away.

**Drill:** add `func OutgoingTimeout(ctx context.Context, reserve time.Duration) (string, error)`. With no deadline on `ctx`, return `""` and nil (send no header). Otherwise compute `time.Until(deadline) - reserve`; if that is `<= 0`, return an error wrapping `context.DeadlineExceeded`; else return `EncodeTimeout` of it. Test with `context.WithTimeout(context.Background(), 2*time.Second)` and a 100 ms reserve: `DecodeTimeout` of the result must be at most 1.9 s and more than 1.5 s. Add cases for no deadline and for an already-expired context.

---

## 7. gRPC vs REST

### Beyond the lesson's table

| Concern | gRPC | REST/JSON |
|---|---|---|
| HTTP caching / CDNs | every call is a POST; not cacheable by standard HTTP caches | GET responses cache with `Cache-Control`/`ETag` |
| Schema evolution | enforced by field numbers (section 1) | by convention; easy to break silently |
| Payload size and CPU | small, cheap to parse | larger, slower to parse; compresses well |
| Errors | 17 codes plus structured details | HTTP status plus whatever body you design |
| Tooling | `grpcurl` needs `.proto` files or server reflection | `curl`, browser dev tools |
| Health checks | standard `grpc.health.v1.Health` service | usually a `/healthz` endpoint |
| Webhooks and third parties | rare | the norm |

### Bridges
You rarely have to choose only one:
- **gRPC-Gateway** generates a REST/JSON reverse proxy from `google.api.http` annotations in your `.proto`. One implementation, two front doors. `HTTPStatusFromCode` in the exercise is its kind of mapping.
- **gRPC-Web** lets browsers call gRPC services through a translating proxy (Envoy, for example), because browsers can't read HTTP/2 trailers.
- **Connect** ([connectrpc.com](https://connectrpc.com/)) serves the gRPC, gRPC-Web and its own simpler HTTP protocol from the same Go handlers, using `net/http`.

### Serving both on one port
A Go server can route by request: gRPC requests are HTTP/2 with a `content-type` of `application/grpc` or `application/grpc+<codec>`. Everything else goes to the REST mux.

Watch the prefix trap: `strings.HasPrefix(ct, "application/grpc")` also matches `application/grpc-web`, which is a different protocol and must not reach a native gRPC handler.

**Drill:** add `func IsGRPCRequest(r *http.Request) bool`: true only when `r.ProtoMajor == 2` and the content type is exactly `application/grpc` or starts with `application/grpc+`. Test it with `httptest.NewRequest` (set `r.ProtoMajor = 2` and the header by hand) for `application/grpc`, `application/grpc+proto`, `application/grpc+json`, `application/grpc-web`, `application/json`, and an HTTP/1.1 request with `application/grpc`.

---

## Further reading
- [gRPC: Core concepts](https://grpc.io/docs/what-is-grpc/core-concepts/)
- [gRPC: Status codes](https://grpc.io/docs/guides/status-codes/)
- [gRPC: Deadlines](https://grpc.io/docs/guides/deadlines/)
- [gRPC over HTTP/2 protocol spec](https://github.com/grpc/grpc/blob/master/doc/PROTOCOL-HTTP2.md)
- [Protobuf: Language guide (proto3)](https://protobuf.dev/programming-guides/proto3/)
- [Protobuf: Encoding](https://protobuf.dev/programming-guides/encoding/)
- [Protobuf: Proto best practices](https://protobuf.dev/programming-guides/dos-donts/)
- [Go: package `encoding/binary`](https://pkg.go.dev/encoding/binary)

Back to [the lesson](README.md).
