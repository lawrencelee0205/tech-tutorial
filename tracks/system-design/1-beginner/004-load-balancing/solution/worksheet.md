# Worksheet: balancing an e-commerce API (solution)

## 1. Capacity
- All healthy: 12,000 / 800 = **15 instances**
- Survive one AZ down: the 2 remaining AZs must carry 12,000 req/s, so 15 instances across 2 AZs = 7.5 → **8 per AZ, 24 total**
- Cost: 24 vs 15 is **60% more** instances, idling most of the time. Alternatives: accept degraded service during an AZ loss (shed low-priority traffic, autoscale up and tolerate a few minutes of overload), or use more AZs: with 4 AZs you need 15 / 3 = 5 per AZ = 20 total (33% overhead). The more failure domains you spread across, the cheaper the redundancy.

## 2. Detection time
- Worst case ≈ 3 checks × 5 s = **~15 s** (plus check timeout)
- That instance receives 10,000 / 10 = 1,000 req/s → up to **~15,000 failed or hanging requests**
- Reduce it:
  1. **Passive health checks / outlier detection**: eject after a burst of real-request timeouts or 5xx, typically within a second or two
  2. **Retries on a different backend** for idempotent requests (with a retry budget so retries can't double load)
  3. Tight request timeouts so clients don't hang for 30 s on a dead backend; least-outstanding-requests balancing also starves a backend that stops completing requests

## 3. Pick the algorithm
a) **Round robin.** Uniform work, equal servers; simplest wins.
b) **Weighted round robin** (weight 2 for the big ones), or least outstanding requests, which adapts automatically.
c) **Least outstanding requests** (or power of two choices). Round robin would keep stacking reports onto a server that's already busy with three of them. Even better: move `/reports` to its own pool or an async job (lesson 005).
d) **Consistent hashing** on the key, so adding or removing a cache server only remaps a small share of keys (lesson 008).
e) **Least connections.** Watch out: after a deploy or scale-up, new servers get no existing connections. Rebalance by gradually closing connections (clients reconnect) or capping connections per server.

## 4. L4 or L7?
a) **L7**: needs the HTTP path.
b) **L4**: it's the Postgres wire protocol, not HTTP (or a protocol-aware proxy such as PgBouncer/pgpool).
c) **L7**: must decrypt and modify HTTP.
d) **L4 (UDP)**: raw throughput, no HTTP to inspect.

## 5. The cart that disappears
Problems with sticky sessions:
1. **Instance dies or is redeployed → those users' carts vanish.** Every deploy logs people out or empties carts.
2. **Uneven load**: a few heavy users (or one corporate NAT IP with thousands of users) pin to one server; new instances from autoscaling get no existing users.
3. **Draining is slow**: you must wait for sessions to expire before removing a server, which slows deploys and scale-in.

Fix: make the app **stateless**. Store the cart in Redis (with a TTL and replication if losing it is unacceptable) or in the database for logged-in users; keep only a session ID in the cookie. Then any instance can serve any request, round robin works, and instances are disposable. The cost is one extra ~1 ms network hop per request, which is almost always worth it.
