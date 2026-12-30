BEGIN;
CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA IF NOT EXISTS rag;
CREATE TABLE IF NOT EXISTS rag.semantic_passages (
    model text NOT NULL,
    revision text NOT NULL,
    place_id integer NOT NULL REFERENCES public.tourist_places(id),
    passage_no integer NOT NULL CHECK (passage_no >= 0),
    indexed_text text NOT NULL,
    embedding vector(384) NOT NULL CHECK (vector_norm(embedding) > 0),
    metadata jsonb NOT NULL,
    PRIMARY KEY (model, revision, place_id, passage_no)
);
COMMIT;
