-- Needs the pgvector/pgvector:pg17 image (see the track README).
-- public stays on the search_path in case the extension was already installed there.
SET search_path TO lesson, public;
CREATE EXTENSION IF NOT EXISTS vector;

-- Hand-made 3-dimensional "embeddings" you can reason about: [animal, vehicle, food].
-- Real embeddings have hundreds of dimensions, but the maths is the same.
CREATE TABLE documents (
    id        integer PRIMARY KEY,
    title     text NOT NULL,
    embedding vector(3) NOT NULL
);
INSERT INTO documents VALUES
    (1, 'Lion',       '[10, 0, 0]'),
    (2, 'Kitten',     '[0.9, 0, 0.3]'),
    (3, 'Wolf',       '[8, 1, 0]'),
    (4, 'Sports car', '[0, 9, 0]'),
    (5, 'Bicycle',    '[0.2, 0.8, 0]'),
    (6, 'Pizza',      '[0, 0, 1]'),
    (7, 'Hot dog',    '[0.3, 0, 0.9]'),
    (8, 'Horse cart', '[0.7, 0.7, 0]');

-- 30k random 8-dimensional vectors, for indexing. Deterministic.
SELECT setseed(0.12);
CREATE TABLE items (
    id        integer PRIMARY KEY,
    embedding vector(8) NOT NULL
);
INSERT INTO items
SELECT i, array_agg(random()::real ORDER BY d)::vector(8)
FROM generate_series(1, 30000) AS i, generate_series(1, 8) AS d
GROUP BY i;
