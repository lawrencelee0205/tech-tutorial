# Worksheet: the API layer of a food-delivery platform

Scenario: a food-delivery platform is splitting its monolith into services and redesigning its APIs. You are asked to propose the API styles, the gateway layout and the push mechanisms.

Facts (all approximate):
- **3M daily users** on iOS, Android and web; each opens the home screen ~**4 times/day**; dinner peak is ~**2,000 home-screen loads/s**
- **20,000 restaurants**, many integrated through their own POS software (written by third-party vendors)
- **40,000 couriers** online at peak, each app sending a GPS position every **4 s**
- **150,000** customers watching a live order-tracking screen at peak
- **2M orders/day**; ~**25 internal services** (orders, menus, users, ratings, logistics, payments, ...)
- Mobile round-trip time ~**150 ms**; a hop inside the data centre ~**1 ms**

## 1. Pick a style per interface
For each, choose REST, gRPC, GraphQL (or "REST via a BFF"), and give the one reason that decided it.

| Interface | Style | Deciding reason |
|---|---|---|
| a) Orders service → payments service | | |
| b) iOS/Android app → backend | | |
| c) Web app → backend | | |
| d) Restaurant POS vendors → "accept order", "mark ready", "update menu" | | |
| e) Internal admin tool (support agents look up an order, its customer, courier and payments on one screen) | | |
| f) Logistics service → routing service, streaming ETA updates | | |

## 2. The home screen
The home screen shows: profile, saved addresses, active order, promotions, a list of 30 restaurants (with rating and delivery ETA), and recommendations.

**a) Round trips.** Today the app calls 6 REST endpoints one after another on a warm connection. Total server time across the 6 calls is ~190 ms. Estimate the screen latency.

Now one BFF call does the fan-out inside the data centre, with a critical path of ~130 ms of server time. Estimate again.

**b) Over-fetching.** `GET /restaurants` returns full restaurant objects, ~**4 KB** each. The home screen needs ~**300 B** per restaurant. How many bytes per home-screen load are wasted, and roughly how much per day?

**c) N+1.** The team proposes GraphQL instead of a BFF. The query is `restaurants(first: 30) { id name rating deliveryEta }`, where `rating` comes from the ratings service and `deliveryEta` from the logistics service. How many downstream calls per query with naive resolvers, and per second at peak? What is the fix, and what does it need from the other teams?

**d) Caching.** Which parts of the home screen could a CDN cache, and does your choice between a REST BFF and GraphQL change that?

## 3. Live tracking
**a)** If each tracking screen polls `GET /orders/{id}/tracking` every 4 s, what request rate does that create at peak? What share of the responses would you expect to contain new information?

**b)** Customer tracking screen: polling, SSE or WebSockets? Why?

**c)** Courier app sending positions (40,000 couriers, every 4 s): how many position updates/s arrive, and how would you transport them?

**d)** What happens to the live connections when you deploy the tracking service, and what do you do about it?

## 4. Restaurant notifications
New orders, cancellations and "courier arriving" events must reach the restaurants' POS systems. About **3 events per order**.

**a)** Event volume per day and per second on average. Dinner peak is ~5× the average; what is the peak rate?

**b)** Design the webhook delivery: what goes in each request, how a POS vendor knows it's really from you, and what happens when an endpoint is down for 2 hours during dinner.

**c)** A retry delivers `order.cancelled` before the original `order.created`. How does the receiver cope, and how can your event design make it easier?

**d)** Some small POS vendors can't expose a public HTTPS endpoint. What do you offer them?

## 5. Gateway layout
Draw the path from each client type (mobile, web, POS vendors, admin tool) to the services. Then place each responsibility in the **edge gateway**, a **BFF**, or a **domain service**:

TLS termination · access-token validation · per-partner rate limits · home-screen aggregation · delivery-fee calculation · "may this user cancel this order?" · adapting responses for old app versions · CORS

```



```

## 6. Evolving the API
**a)** The mobile team wants to replace `eta_minutes` (an integer) with `eta: { min, max }`. About **8%** of users run app versions older than 6 months. Write the rollout plan.

**b)** The partner API gains a new order status `scheduled` (orders placed for later). Is adding an enum value safe for the POS vendors? What should you have said in the API docs on day one?

**c)** Which versioning strategy would you use for the partner API, and which for the mobile BFF? Are they the same?
