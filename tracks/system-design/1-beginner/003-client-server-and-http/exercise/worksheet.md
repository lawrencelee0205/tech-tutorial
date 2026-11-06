# Worksheet: an API for a far-away user

Assumptions:
- Your API runs in us-east. A user in Sydney has a **200 ms** round trip to it.
- DNS lookup (cache miss, nearby resolver): **30 ms**. Server processing time: **20 ms**.
- TLS 1.3 unless stated otherwise.

Show your working.

## 1. Request latency
First request on a brand-new connection:

Second request on the same kept-alive connection:

The same first request if the server only supported TLS 1.2:

You add a CDN edge in Sydney (10 ms RTT from the user) that terminates TCP/TLS and keeps a warm, already-open connection to us-east. First request now:

## 2. HTTP/1.1 vs HTTP/2
A web page needs 60 small API/asset requests to one host, RTT 50 ms. Ignore bandwidth and server time.

HTTP/1.1 with 6 parallel connections (no pipelining), connections already open:

HTTP/2, one connection, all 60 sent at once:

Where can HTTP/2 still stall, and what does HTTP/3 change?

## 3. Safe to retry?
The client timed out. For each, may a generic HTTP client retry automatically? Why?

a) `GET /orders/42`

b) `POST /orders`

c) `PUT /users/7/email` with body `{"email": "a@b.com"}`

d) `DELETE /carts/9/items/3`

e) `PATCH /accounts/5` with body `{"balance_delta": -50}`

f) `POST /payments` with an `Idempotency-Key: 7f3c...` header

## 4. Pick the status code
a) User created successfully:

b) Sign-up with an email that's already registered:

c) Request body isn't valid JSON:

d) Valid JSON, but `"quantity": -3`:

e) No auth token:

f) Valid token, but the order belongs to another customer:

g) Client exceeded its quota:

h) The app's database is down for a failover:

i) The load balancer waited 30 s for the app and gave up:

j) Successful delete, nothing to return:

## 5. Fix the API
An existing service exposes:

```
POST /getUserOrders        {"userId": 7}
GET  /deleteOrder?id=55
POST /orders/55/update     {"status": "cancelled"}
GET  /orders?page=9000
```

Rewrite each endpoint and say what was wrong with it.
