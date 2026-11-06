# Worksheet: replicas, quorums and stale reads

## 1. Quorum math
A key-value store keeps N = 3 replicas: one in **us-east** (where the coordinator runs), one in **us-west**, one in **eu-west**. Round trip from the coordinator: us-east **1 ms**, us-west **70 ms**, eu-west **80 ms**.

Write latency (ignoring processing) with W = 1, W = 2, W = 3:

Read latency with R = 1, R = 2, R = 3 (the coordinator asks all replicas and waits for the fastest R):

Which (W, R) gives up-to-date reads with the lowest *total* latency for a workload that is 95% reads? Show the average.

eu-west becomes unreachable. Which of your configurations still accept writes? Still serve reads?

## 2. Replication lag
A Postgres primary normally writes **1,000 rows/s**. A nightly batch job raises that to **5,000 rows/s for 10 minutes**. The async read replica can apply at most **4,000 rows/s**.

Backlog of unapplied rows at the end of the batch job:

Roughly how many seconds behind is the replica at that moment?

After the job ends, how long until the replica catches up?

What do users of a "My orders" page served from the replica see during that window, and what would you do?

## 3. Choose C or A
For each, during a network partition, should the system refuse (consistency) or answer with possibly stale/conflicting data (availability)? One line of reasoning each.

a) Bank transfers between accounts:

b) Shopping cart contents:

c) Booking the last seat on a flight:

d) Like counter on a post:

e) Username uniqueness at sign-up:

f) A product's description and price on a catalog page:

## 4. Read-your-writes
Users edit a document title, are redirected to the document page, and often see the old title. The page reads from replicas with ~0.5 s typical lag (30 s during incidents). Give three fixes and one downside of each.
