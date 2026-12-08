# Worksheet: storage for a second-hand sports gear marketplace

Prompt: *"Choose the data stores for a marketplace where people buy and sell used sports gear (bikes, skis, climbing kit). Sellers create listings with photos; buyers search, message sellers and place orders. Payment goes through an external provider."*

Given by the "interviewer" when you ask:
- **5M** registered users, **400k** daily active users
- **2M** active listings, **20M** in total (sold and expired ones are kept); ~**2 KB** per listing row
- Attributes differ by category: a bike has frame size and wheel size, a ski has length and binding type; there are ~**300** categories and they change monthly
- **50,000** new listings/day, **6** photos each; each photo is stored in 3 sizes totalling ~**1 MB**
- **50M** listing views/day and **10M** searches/day; peak traffic is **3×** the average
- **30,000** orders/day
- **5M** chat messages/day, ~**300 bytes** each; conversations must be kept for **3 years**
- Every listing view is logged as an event (~**200 bytes**) for analytics and recommendations
- The team: **8** engineers, one of whom does most of the infrastructure work; everything runs on one cloud provider

## 1. Access patterns (5 min)
List the most important reads and writes. For each: rough rate, latency target, how stale it may be, and its shape (point lookup, range by key, transaction, ranked search, aggregate).

| Pattern | Rate | Latency | Staleness allowed | Shape |
|---|---|---|---|---|
| | | | | |
| | | | | |
| | | | | |
| | | | | |
| | | | | |

Which pattern needs a multi-row transaction?

## 2. Estimates (5 min)
Listing views and searches per second (average and peak):

Size of the listings table:

Photo storage after one year of new listings, and for all 20M listings:

Chat messages per second, and storage per year and for 3 years:

View events per day and per year:

Which of these would you *not* put in the main transactional database, and why?

## 3. Pick a store for each data set (5 min)
For each data set: the store, and one sentence of justification. Name the source of truth.

a) Users, sellers, listings (core fields), orders:

b) Category-specific listing attributes:

c) Photos:

d) Search over listings (text, price, size, location, facets):

e) Chat messages:

f) View events:

g) "Recently viewed" per user and the listing-page cache:

How many distinct stores did you end up with? Is that right for this team?

## 4. Model two of them (5 min)
**a) Listing attributes.** Which fields are real columns and which go in a flexible field? Write the table (or document) and the index that serves "bikes, brand Acme, frame 52–56 cm, under €800".

**b) Messages.** Write the table (SQL, CQL or DynamoDB keys) that serves "the last 50 messages in a conversation" and "my conversations, most recent first".

## 5. Denormalization and keeping copies in sync (5 min)
The search results page shows: title, price, first photo, seller name, seller rating and favourite count. Which of these are copies of data owned elsewhere?

How does each copy get updated, and how stale may it be?

A seller changes their display name. What happens, step by step?

## 6. Costs and what changes at 10× (5 min)
List the operational work each store you chose adds for an 8-person team.

At 10× (50M DAU, 50M messages/day, 500M views/day), which data set moves first, and to what? What stays in Postgres?
