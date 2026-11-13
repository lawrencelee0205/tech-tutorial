# 008 · gRPC basics

> Track: `backend` · Level: intermediate · Time: ~30 min

## Why it matters (2 min)
Most internal service-to-service traffic at scale is gRPC: a typed contract, compact binary messages, streaming, and deadlines that cross the network. Choosing gRPC vs REST for an API, designing the `.proto` so it can evolve without breaking clients, and mapping errors to the right status codes are decisions that outlive any code a generator writes. This lesson builds the wire-level pieces by hand (stdlib only) so the generated code is no longer magic.

## Core concepts (8–10 min)

**The contract is a `.proto` file.** `protoc` generates client and server code in any language:

```proto
syntax = "proto3";
package orders.v1;

service OrderService {
  rpc GetOrder(GetOrderRequest) returns (Order);                       // unary
  rpc WatchOrders(WatchOrdersRequest) returns (stream OrderEvent);     // server streaming
}

message GetOrderRequest { string id = 1; }
message Order {
  string id = 1;
  int64 amount_cents = 2;
  reserved 3;            // a deleted field: never reuse its number
}
```

Field **numbers** (not names) go on the wire. Evolve safely: add new fields with new numbers, never change or reuse a number, and version the package (`orders.v1` to `orders.v2`) for breaking changes.

**On the wire:** one RPC = one HTTP/2 stream. Headers carry `:path /orders.v1.OrderService/GetOrder`, `content-type: application/grpc` and `grpc-timeout`. Each message is **length-prefixed**: 1 flag byte + 4-byte big-endian length + protobuf bytes. The result comes in **trailers**: `grpc-status` and `grpc-message`. HTTP/2 multiplexes many concurrent RPCs over one TCP connection.

**Four call types:** unary, server streaming, client streaming, bidirectional streaming.

**Status codes** are gRPC's own (17 of them), not HTTP's. The most useful ones:

| gRPC code | Meaning | HTTP equivalent |
|---|---|---|
| `InvalidArgument` | bad input, don't retry | 400 |
| `NotFound` | 404 | 404 |
| `DeadlineExceeded` | ran out of time | 504 |
| `Unavailable` | transient, **safe to retry** | 503 |
| `Internal` | server bug | 500 |

**Deadlines propagate.** The client's remaining budget goes into `grpc-timeout`; the server turns it into its `ctx` deadline and passes it on to its own calls. One deadline set at the edge bounds the whole call tree (lesson 006).

**gRPC vs REST:**

| | gRPC | REST/JSON |
|---|---|---|
| Contract | `.proto`, generated typed clients | OpenAPI (optional), hand-written or generated |
| Payload | binary protobuf, small and fast | JSON, human-readable |
| Streaming | built in | SSE / WebSockets bolted on |
| Browsers / public APIs | needs gRPC-Web or a gateway | native |
| Debugging | `grpcurl`, needs the schema | `curl` |

Rule of thumb: gRPC for internal service-to-service traffic, REST (or gRPC-Gateway in front of gRPC) for public and browser clients.

## Hands-on (10–15 min)
In `exercise/wire.go`, implement the stdlib-only pieces of the protocol:

1. `EncodeFrame` / `DecodeFrame`: length-prefixed message framing, with a max size check.
2. `CodeFromHTTPStatus`: what a gRPC client reports when a proxy answers with a plain HTTP error.
3. `EncodeTimeout` / `DecodeTimeout`: the `grpc-timeout` header.

```bash
cd tracks/backend
go test -race ./2-intermediate/008-grpc-basics/exercise/
```

Done = `ok`. Stuck for 10+ minutes? Look at `solution/`.

Real-world next step (needs network access for modules): `go get google.golang.org/grpc`, install `protoc` with `protoc-gen-go` and `protoc-gen-go-grpc`, generate code from the `.proto` above, and work through the [Go quick start](https://grpc.io/docs/languages/go/quickstart/). Use [`grpcurl`](https://github.com/fullstorydev/grpcurl) to poke at it.

## Check yourself
1. Why must `DecodeFrame` check the length against `maxSize` before allocating?
2. Why does a plain HTTP 404 from a proxy become `Unimplemented`, not `NotFound`?
3. Your service has 2 s of its 3 s budget left and calls a downstream gRPC service. What does it send, and why does `EncodeTimeout` round up instead of down?

<details>
<summary>Answers</summary>

1. The length comes from the network. A corrupt or malicious frame claiming 4 GiB would make you allocate 4 GiB before reading a single byte: an easy denial of service. gRPC servers default to a 4 MB receive limit for this reason.
2. A 404 without `grpc-status` means the request never reached a gRPC handler: the path `/package.Service/Method` doesn't exist at that endpoint (wrong service, wrong host, misrouted). That is "method not implemented here", not "the resource you asked for doesn't exist".
3. It sends `grpc-timeout` with ~2 s (minus a margin if you want time to handle the response), e.g. `2000000u`. Rounding down could make the server's deadline expire a hair *before* the client's, so the server gives up on work the client was still willing to wait for; rounding up by at most one unit is harmless.

</details>

## Go deeper (optional)
- [DEEP-DIVE.md](DEEP-DIVE.md): one extra section per concept above (the .proto contract, protobuf encoding, the HTTP/2 wire format, call types, status codes, deadlines, gRPC vs REST), each with a drill
- [gRPC core concepts](https://grpc.io/docs/what-is-grpc/core-concepts/)
- [gRPC over HTTP/2 protocol spec](https://github.com/grpc/grpc/blob/master/doc/PROTOCOL-HTTP2.md)
- [HTTP to gRPC status code mapping](https://github.com/grpc/grpc/blob/master/doc/http-grpc-status-mapping.md)
- [Protobuf: updating a message type](https://protobuf.dev/programming-guides/proto3/#updating)

## Next
→ [009 · Retries, timeouts and circuit breakers](../../3-advanced/009-retries-timeouts-circuit-breakers/)
