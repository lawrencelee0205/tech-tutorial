# Worksheet: photo-sharing app

Assumptions:
- 10M daily active users
- Each user views 50 photos per day and uploads 2
- Average photo: 500 KB (after compression); we keep 3 replicas

Show your working. Round aggressively.

## 1. Read traffic
Photo views per day:

Average read QPS:

Peak read QPS (assume 3× average):

## 2. Write traffic
Uploads per day:

Average write QPS:

Read:write ratio, and what it suggests about the design:

## 3. Storage
New photo data per day (one copy):

Per year, including 3 replicas:

## 4. Bandwidth
Average outbound bandwidth for photo views (GB/s, then Gbps):

Can a handful of app servers serve this directly? What would you use instead?

## 5. Latency
The feed page shows 30 photos. The current code loads each photo's metadata with a separate DB query, one after another.

Page time if the DB is in the same data center (~1 ms per query):

Page time if the DB is in another region (~80 ms per query):

Two ways to fix it:
