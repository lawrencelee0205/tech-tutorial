# Worksheet: order processing during a flash sale

Setup: when an order is placed, the API saves it and publishes `OrderCreated`. Consumers send a confirmation email, award loyalty points, and reserve stock in the warehouse system.

## 1. Backlog math
- Normal traffic: **500 orders/s**. During a 2-hour flash sale: **3,000 orders/s**.
- 20 consumer workers, each processes **100 messages/s**.

Total consumer throughput:

Backlog at the end of the 2-hour sale:

How long does a message published at the very end of the sale wait before it's processed?

After the sale (back to 500/s), how long until the backlog is drained?

How many workers would keep up with the sale? The stock-reservation consumer writes to a warehouse DB that tops out at 2,500 writes/s. Does adding workers fix that consumer?

## 2. Make the consumers idempotent
Each message is occasionally delivered twice. For each consumer, what goes wrong with a duplicate, and how do you make it safe?

a) Award loyalty points (`UPDATE customers SET points = points + 50`):

b) Send the confirmation email through an email provider's API:

c) Reserve stock via the warehouse system's HTTP API:

## 3. Spot the bug
```python
def place_order(req):
    order = db.insert_order(req)        # commits
    broker.publish("OrderCreated", order.id)
    return 201, order
```
List the failure modes. Then sketch the fix.

## 4. Retries and the DLQ
One `OrderCreated` message has a malformed address that crashes the stock consumer every time.

What happens with no retry limit?

Policy: 5 attempts in total; the wait before each retry starts at 1 s and doubles. How long until it lands in the DLQ (ignore processing time)?

What should happen when a message lands in the DLQ?

The warehouse requires stock operations for the same order in order (reserve before release). What does sending a message to the DLQ do to that guarantee?
