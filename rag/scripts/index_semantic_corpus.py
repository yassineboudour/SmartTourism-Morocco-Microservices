"""Index the national corpus, using committed passages as the checkpoint."""
import json
try:
    import resource
except ImportError:  # Windows
    resource = None
import sys
from pathlib import Path
from time import perf_counter

import psycopg

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from psycopg.types.json import Jsonb
from rag.src.national_enrichment import write_json_atomic
from rag.src.semantic import MODEL, REVISION, load_model, passages, vector_literal

UPSERT = """
INSERT INTO rag.semantic_passages VALUES (%s,%s,%s,%s,%s,%s::vector,%s)
ON CONFLICT (model,revision,place_id,passage_no) DO UPDATE
SET indexed_text=excluded.indexed_text, embedding=excluded.embedding, metadata=excluded.metadata
"""


def peak_rss():
    if resource is None:
        return None
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports bytes; Linux reports kilobytes.
    return rss if sys.platform == "darwin" else rss * 1024


def main():
    start = perf_counter()
    rows = json.loads((ROOT / "rag/data/processed/national_tourism_corpus_documentary.json").read_text(encoding="utf-8"))["places"]
    ids = {r["place_id"] for r in rows}
    if len(rows) != len(ids) or len(ids) != 2952:
        raise ValueError("Unexpected corpus coverage")
    model = load_model()
    start_sample = perf_counter()
    sample = model.encode(["Un jardin à Marrakech", "A garden in Marrakech",
                           "حديقة في مراكش", "A currency museum"], normalize_embeddings=True)
    for vector in sample:
        vector_literal(vector)
    sample_metrics = {"shape": list(sample.shape), "seconds": perf_counter() - start_sample,
                      "cosine_from_french": (sample @ sample[0]).tolist(),
                      "peak_rss_bytes": peak_rss()}
    prepared = [(row, list(passages(row, model.tokenizer, model.max_seq_length))) for row in rows]
    if any(not pieces for _, pieces in prepared):
        raise ValueError("Empty document")
    generated = 0
    with psycopg.connect() as conn:
        conn.execute((ROOT / "database/05_semantic_passages.sql").read_text(encoding="utf-8"))
        live = dict(conn.execute("SELECT id, external_id FROM public.tourist_places").fetchall())
        if set(live) != ids or any(live[r["place_id"]] != r["external_id"] for r in rows):
            raise ValueError("Corpus and PostgreSQL identifiers differ")
        for offset in range(0, len(prepared), 16):
            batch = prepared[offset:offset + 16]
            with conn.transaction(), conn.cursor() as cur:
                old = {text: vector for text, vector in cur.execute(
                    """SELECT indexed_text, embedding::text FROM rag.semantic_passages
                    WHERE model=%s AND revision=%s AND place_id=ANY(%s)""",
                    (MODEL, REVISION, [row["place_id"] for row, _ in batch]),
                )}
                missing = sorted({text for _, pieces in batch for text in pieces} - old.keys())
                if missing:
                    vectors = model.encode(missing, batch_size=16, normalize_embeddings=True)
                    old.update((text, vector_literal(vec)) for text, vec in zip(missing, vectors, strict=True))
                    generated += len(missing)
                values = []
                for row, pieces in batch:
                    pid = row["place_id"]
                    metadata = {k: row[k] for k in (
                        "name", "category", "description", "description_type", "documentary_status",
                        "quality_flags", "sources", "source_urls", "external_id", "latitude", "longitude")}
                    metadata["city"] = (row.get("description_facts") or {}).get("locality", {}).get("value")
                    values.extend((MODEL, REVISION, pid, n, text, old[text], Jsonb(metadata))
                                  for n, text in enumerate(pieces))
                    cur.execute("""DELETE FROM rag.semantic_passages WHERE model=%s AND revision=%s
                                AND place_id=%s AND passage_no >= %s""", (MODEL, REVISION, pid, len(pieces)))
                cur.executemany(UPSERT, values)
            conn.commit()
            if offset % 320 == 0:
                print(f"{offset + len(batch)}/{len(prepared)}", flush=True)
    report = {"model": MODEL, "revision": REVISION, "dimension": 384, "places": len(rows),
              "passages": sum(len(p) for _, p in prepared), "encoded_this_run": generated,
              "seconds": perf_counter() - start, "sample": sample_metrics,
              "multi_passage_examples": [{"place_id": row["place_id"], "passages": len(p)}
                                         for row, p in prepared if len(p) > 1][:10],
              "peak_rss_bytes": peak_rss()}
    report_path = ROOT / "rag/reports/semantic_index_report.json"
    if generated == 0 and report_path.exists():
        previous = json.loads(report_path.read_text(encoding="utf-8"))
        if previous.get("revision") == REVISION and previous.get("passages") == report["passages"]:
            report = {**previous, "resume_check": report}
    write_json_atomic(report_path, report)
    print(report)


if __name__ == "__main__":
    main()
