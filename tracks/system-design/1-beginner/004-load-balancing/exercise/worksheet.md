# Worksheet: balancing an e-commerce API

Assumptions:
- Peak traffic: **12,000 requests/s**
- One app instance handles **800 requests/s** at its 70% CPU target
- The fleet is spread evenly across **3 availability zones (AZs)**

## 1. Capacity
Instances needed at peak if everything is healthy:

Instances needed so that losing a whole AZ at peak is survivable (how many per AZ, and total):

What does that cost you, and is there a cheaper alternative?

## 2. Detection time
10 instances share 10,000 requests/s evenly. One instance hangs (accepts connections, never responds). Health checks: every 5 s, eject after 3 consecutive failures.

How long until it's ejected (worst case, roughly)?

How many requests could fail in that window?

Two ways to reduce the damage:

## 3. Pick the algorithm
a) Identical instances, all requests take ~20 ms:

b) Mixed fleet: half the instances are twice as large as the others:

c) Most requests take 10 ms, but `/reports` requests take 5–30 s:

d) A fleet of cache servers where each key should land on the same server:

e) WebSocket chat servers holding long-lived connections:

## 4. L4 or L7?
a) Route `/api/*` to the API service and `/images/*` to an image service:

b) Load-balance a PostgreSQL read-replica pool:

c) Terminate TLS and add a request ID header to every request:

d) A multiplayer game using UDP with millions of packets/s:

## 5. The cart that disappears
The shopping cart is kept in each app server's memory, so the team enabled sticky sessions. List three problems this causes, then describe the fix.
