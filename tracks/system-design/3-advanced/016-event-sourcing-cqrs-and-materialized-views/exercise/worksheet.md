# Worksheet: seat inventory for a concert ticketing platform

Prompt: *"Our ticketing platform sells reserved seats for concerts. Customers hold seats for 10 minutes while they pay; unpaid holds expire. Support keeps asking 'what happened to this order?', organisers want live sales numbers, and chargebacks need evidence of who bought which seat when. The team proposes event sourcing with CQRS for seat inventory and orders. Review the proposal and design it."*

Given by the "interviewer" when you ask:
- **400,000 completed orders/day** on average, **2 seats** per order on average
- A completed order writes **5 events** (`SeatsHeld`, `OrderPlaced`, `OrderPaid`, `SeatsSold`, `TicketsIssued`); an abandoned checkout writes **2** (`SeatsHeld`, `HoldExpired`). There are **2 abandoned checkouts per completed order**
- An event is about **500 bytes** including metadata. Financial records must be kept **7 years**
- Big on-sales: a **60,000-seat stadium** sells out in **15 minutes**; the first minute runs at **5×** the average rate of those 15 minutes. **500,000** people in the waiting room watch the seat map and refresh it every **5 s**
- One append (load stream, check, commit) holds a stream for about **5 ms**. A projector processes about **5,000 events/s**

## 1. Is event sourcing worth it here? (5 min)
For each part, apply the test (history required? sequence of facts? several read models? can the team operate it?) and choose: event sourcing, state + outbox, or state + CDC.

a) Seat inventory and orders:

b) Venue catalogue (venues and seat layouts, edited a few times a year by staff):

c) Customer profiles (name, email, preferences):

## 2. Events and aggregates (5 min)
Sketch the events for one order's life, including an expired hold and a refund. Which aggregate (stream) does each event belong to?

What invariant must the inventory aggregate enforce?

Choose the aggregate boundary for seat inventory: one stream per show, per section, or per seat? Justify it with section 3's numbers.

## 3. Estimates (5 min)
Events per day, and per second on average:

Event store size per year and over 7 years:

Append rate on seat inventory during the stadium on-sale (average and first minute). Can one stream per show handle it?

Seat map reads per second during the on-sale. Where are they served from?

Time to rebuild one projection from 2 years of events with one projector:

## 4. Read models (5 min)
For each, say what it stores, its key, which events it consumes, and how stale it may be:

a) Seat map (per show, shown to buyers):

b) "My tickets" (per customer):

c) Organiser sales dashboard (tickets and revenue per show per day):

d) Support needs to find orders by the buyer's email. What pattern is this, and what does it store?

## 5. Consistency (5 min)
A buyer pays and is redirected to "My tickets" 2 s later. During the on-sale the projection lags up to 60 s. What happens, and how do you fix it?

The seat map shows a seat as free that was held 3 s ago. A buyer clicks it. What happens, and is that acceptable?

A developer suggests the hold command checks the seat map view to save a stream load. Your answer:

## 6. Change over time (5 min)
Old `SeatsHeld` events stored `"price": 49.5` (euros, as a float). New code needs `price_minor` (integer cents) and `currency`. How do you handle the two years of old events?

A customer asks to be erased under GDPR. Their name and email appear in events. What do you do, and what do you keep?

A new requirement: "show organisers how many holds expired per show, for every show since launch". What does event sourcing give you here, and what would a state-based design have needed in advance?
