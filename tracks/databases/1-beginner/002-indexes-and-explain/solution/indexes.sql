-- Q1: equality on user_id, then sorted by created_at -> composite index in that order.
--     The index is already sorted, so Postgres reads 20 entries and stops.
CREATE INDEX events_user_created_idx ON events (user_id, created_at DESC);

-- Q2: equality on kind + range on created_at -> equality column first, range column second.
CREATE INDEX events_kind_created_idx ON events (kind, created_at);

-- Q3: filter on an expression -> the index must be on that same expression.
CREATE INDEX events_country_idx ON events ((payload ->> 'country'));
