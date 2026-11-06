-- Cosine distance ignores vector length and compares direction only, which is what most
-- text-embedding models are trained for. Lion [10,0,0] and Kitten [0.9,0,0.3] point the
-- same way-ish; by L2 (<->) the short Kitten would be much closer to [1,0,0] than the Lion.
CREATE FUNCTION nearest_documents(p_query vector, p_k integer)
RETURNS TABLE (id integer, title text, distance double precision)
LANGUAGE sql STABLE AS $$
    SELECT d.id, d.title, d.embedding <=> p_query
    FROM documents d
    ORDER BY d.embedding <=> p_query
    LIMIT p_k;
$$;

-- HNSW: a layered graph; good recall/speed trade-off, can be built on an empty table.
-- vector_cosine_ops because queries use <=>. An index built with vector_l2_ops is ignored for <=>.
CREATE INDEX items_embedding_idx ON items USING hnsw (embedding vector_cosine_ops);
