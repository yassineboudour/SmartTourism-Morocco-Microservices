\set ON_ERROR_STOP on
SHOW server_version;
SELECT extname, extversion FROM pg_extension WHERE extname IN ('postgis', 'vector') ORDER BY 1;
SELECT count(*) AS tourist_places FROM tourist_places;
BEGIN;
CREATE TEMP TABLE pgvector_smoke_test (embedding vector(3));
INSERT INTO pgvector_smoke_test VALUES ('[1,2,3]'), ('[4,6,3]');
DO $test$
BEGIN
    IF (SELECT count(*) FROM tourist_places) <> 2952 THEN
        RAISE EXCEPTION 'Unexpected tourist_places count';
    END IF;
    IF (SELECT max(embedding <-> '[1,2,3]'::vector) FROM pgvector_smoke_test) <> 5 THEN
        RAISE EXCEPTION 'Unexpected vector distance';
    END IF;
    IF ST_Distance(ST_SetSRID(ST_MakePoint(0,0), 4326),
                   ST_SetSRID(ST_MakePoint(3,4), 4326)) <> 5 THEN
        RAISE EXCEPTION 'Unexpected PostGIS distance';
    END IF;
END
$test$;
SELECT embedding, embedding <-> '[1,2,3]'::vector AS distance
FROM pgvector_smoke_test ORDER BY distance;
ROLLBACK;
