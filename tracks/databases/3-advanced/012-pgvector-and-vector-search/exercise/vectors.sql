-- Exact names and signatures matter: check.sql uses them.

-- TODO: nearest_documents(p_query vector, p_k integer)
--         RETURNS TABLE (id integer, title text, distance double precision)
--   the p_k documents closest to p_query by COSINE distance (operator <=>), closest first
--   Tip: LANGUAGE sql avoids name clashes between the output columns and table columns.

-- TODO: an approximate-nearest-neighbour index on items (embedding) that can serve
--   ORDER BY embedding <=> '[...]' LIMIT k
--   (HNSW is the usual choice; the operator class must match the distance operator.)
