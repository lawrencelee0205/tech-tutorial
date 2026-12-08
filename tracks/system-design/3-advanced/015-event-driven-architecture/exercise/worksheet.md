# Worksheet: an event-driven checkout

Prompt: *"An online shop is splitting the checkout in its monolith into four services, each with its own database: **Order**, **Inventory**, **Payment** and **Shipping**. Design the flow from 'Place order' to 'Order confirmed', twice: once as choreography and once as an orchestrated saga. Then decide which one you would ship."*

Given by the "interviewer" when you ask:
- **500,000 orders/day** on average; during the yearly sale the rate is **20× average for 1 hour**
- About **8 messages** (commands, events, replies) per order across the whole flow
- Payment **authorizes** the card at checkout and **captures** it at dispatch (lesson 011). PSP latency: p50 **400 ms**, p99 **3 s**
- Inventory handles one reservation message in about **25 ms**
- About **3%** of payments are declined, **1%** of orders hit a stock-out, **0.2%** of addresses are rejected by the carrier
- In the sale, **one product** accounts for **40%** of all orders
- Shipping produces a ~**2 MB** invoice PDF per order; the broker's maximum message size is **1 MB**
- The checkout page must show the customer a result: confirmed, declined, or "we'll email you"

## 1. Messages (4 min)
List the messages the flow needs. For each: command or event, who publishes it, who owns its schema, who consumes it.

| Message | Command / event | Publisher | Owner | Consumers |
|---|---|---|---|---|
| | | | | |
| | | | | |
| | | | | |
| | | | | |

What should every message envelope carry, whatever its type?

## 2. Estimates (4 min)
Orders per second (average, sale peak):

Messages per second (average, sale peak). Is the broker the scaling concern?

Payment authorizations in flight at peak (Little's law), at p50 and at p99 latency:

How many Inventory consumers do you need at peak? Now assume reservations are partitioned by **product ID** to keep per-product order. What happens to the hot product's partition during the sale hour?

Orders per day that need a compensation, by cause:

## 3. Choreography (5 min)
Draw the happy path as events between the four services.

```



```

Payment is declined. Which events flow, and which services must subscribe to them?

Product asks to add a **fraud check** before payment. Which services change?

## 4. Orchestrated saga (6 min)
Fill in the steps in order. Mark each step as *compensatable*, *pivot* or *retriable*.

| # | Service | Action | Compensation | Type |
|---|---|---|---|---|
| 1 | | | | |
| 2 | | | | |
| 3 | | | | |
| 4 | | | | |
| 5 | | | | |
| 6 | | | | |

Why this order? Would you reserve stock before or after authorizing payment?

Sketch the orchestrator's states:

```



```

## 5. Failure cases (6 min)
For each, say what the saga does and what the customer sees.

a) The card is declined after stock was reserved.

b) Inventory is down for 10 minutes during the sale.

c) The carrier rejects the address after payment was authorized.

d) The compensation "void authorization" fails because the PSP is down.

e) `StockReserved` for order 981 is delivered twice.

f) The customer cancels order 981 while its `ReserveStock` command is still waiting in the queue.

## 6. Decisions (5 min)
a) Choreography or orchestration for this checkout? Why?

b) How does Shipping hand the 2 MB invoice to the email service?

c) What does the checkout page do while the saga runs?

d) Payment wants to rename `amount` to `amount_minor` in `PaymentAuthorized` and add `currency`. How do you roll that out?

e) Support asks: "Where is order 981, and why is it stuck?" What must exist to answer in under a minute?
