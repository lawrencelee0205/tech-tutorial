# Worksheet: sharding a chat app's messages

Assumptions:
- **50M daily active users**, each sends **40 messages/day**
- Each message row, including indexes: **400 bytes**
- One database node comfortably holds **2 TB** of data; 3 replicas per shard
- Peak = 3× average

## 1. Do you need to shard, and why?
Messages per day:

Average and peak write QPS:

Storage per day and per year (one copy):

Shards needed for one year of data, and total nodes with replicas:

Peak writes per shard with that shard count. Is storage or write throughput driving the shard count?

## 2. Choose the shard key
The main queries:
- Load the latest 50 messages of a conversation (by far the most common)
- Post a message to a conversation
- Search a user's own messages (rare)

Evaluate each candidate: `message_id`, `sender_user_id`, `created_at`, `conversation_id`.

Your pick, and what happens to the rare query:

Where could hot spots still appear with your key?

## 3. Rebalancing
The cluster stores **10 TB** on 4 nodes. You add a 5th. Data copies at **200 MB/s**.

Data moved with `hash(key) mod N`, and how long it takes:

Data moved with consistent hashing, and how long it takes:

Another way to design for resharding from day one:

## 4. Scatter-gather
An admin dashboard needs "the 20 most recent messages flagged as abuse, across all conversations".

What does this query do on your sharded cluster?

With 100 shards, where each shard answers in > 100 ms 1% of the time, how often is the dashboard query slow?

A better way to serve this query:
