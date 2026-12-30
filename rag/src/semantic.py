"""Multilingual passage encoding and exact cosine retrieval."""
from __future__ import annotations

import math
import os
import re
from threading import Lock

MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
REVISION = "e8f8c211226b894fcb81acc59f3b34ba3efd5f42"
DIMENSION = 384
MAX_QUESTION_CHARS = 4000
MAX_QUERY_WINDOWS = 4

_MODEL_LOCK = Lock()
_MODEL_INSTANCE = None


def load_model():
    """Thread-safe lazy loader for MiniLM to avoid duplicate loads in 8 GB RAM."""
    global _MODEL_INSTANCE
    if _MODEL_INSTANCE is not None:
        return _MODEL_INSTANCE
    with _MODEL_LOCK:
        if _MODEL_INSTANCE is None:
            import torch
            from sentence_transformers import SentenceTransformer

            torch.set_num_threads(min(4, max(1, os.cpu_count() or 2)))
            _MODEL_INSTANCE = SentenceTransformer(
                MODEL, revision=REVISION, device="cpu", local_files_only=True
            )
    return _MODEL_INSTANCE


def _clear_model_cache():
    global _MODEL_INSTANCE
    with _MODEL_LOCK:
        _MODEL_INSTANCE = None


load_model.cache_clear = _clear_model_cache  # type: ignore[attr-defined]


def _chunk_text_to_limit(text: str, tokenizer, limit: int, max_windows: int = MAX_QUERY_WINDOWS) -> list[str]:
    """Split a long query into word-bounded windows fitting tokenizer limit."""
    remaining = text.strip()
    windows: list[str] = []

    def fits(chunk: str) -> bool:
        return len(tokenizer.encode(chunk, truncation=False)) <= limit

    while remaining and len(windows) < max_windows:
        if fits(remaining):
            windows.append(remaining)
            break
        low, high = 1, len(remaining) - 1
        while low < high:
            middle = (low + high + 1) // 2
            if fits(remaining[:middle]):
                low = middle
            else:
                high = middle - 1
        boundaries = list(re.finditer(r"\s+", remaining[:low]))
        cut = boundaries[-1].start() if boundaries else low
        piece = remaining[:cut].strip()
        if not piece or not fits(piece):
            raise ValueError("Question exceeds the model token limit")
        windows.append(piece)
        remaining = remaining[cut:].lstrip()
    return windows


def passages(row, tokenizer, limit):
    facts = row.get("description_facts") or {}
    locality = facts.get("locality", {}).get("value")
    prefix = " — ".join(filter(None, (row["name"], row["category"], locality))) + ". "
    remaining = row["description"].strip()

    def fits(text):
        return len(tokenizer.encode(text, truncation=False)) <= limit

    # Keep the source text intact, repeating the heading when it fits.
    if not fits(prefix + remaining[:1]):
        prefix = ""
    while remaining:
        if fits(prefix + remaining):
            yield prefix + remaining
            break
        low, high = 1, len(remaining) - 1
        while low < high:
            middle = (low + high + 1) // 2
            if fits(prefix + remaining[:middle]):
                low = middle
            else:
                high = middle - 1
        boundaries = list(re.finditer(r"\s+", remaining[:low]))
        cut = boundaries[-1].start() if boundaries else low
        piece = remaining[:cut]
        if not piece or not fits(prefix + piece):
            raise ValueError(f"Cannot fit a passage for {row['place_id']}")
        yield prefix + piece
        remaining = remaining[cut:].lstrip()


def vector_literal(vector):
    values = [float(v) for v in vector]
    if len(values) != DIMENSION or not all(map(math.isfinite, values)) or not any(values):
        raise ValueError("Invalid embedding")
    return "[" + ",".join(map(str, values)) + "]"


class SemanticSearch:
    def __init__(self, connection, model):
        self.connection = connection
        self.model = model

    def search(self, question, *, limit=5, category=None, city=None, near=None,
               min_score=0.30, documentary_bonus=0.015, match_names=True):
        question = question.strip()
        if not question:
            return []
        if len(question) > MAX_QUESTION_CHARS:
            raise ValueError("Question exceeds maximum supported length")
        if not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")

        token_count = len(self.model.tokenizer.encode(question, truncation=False))
        if token_count <= self.model.max_seq_length:
            embedding = self.model.encode([question], normalize_embeddings=True)[0]
        else:
            windows = _chunk_text_to_limit(question, self.model.tokenizer, self.model.max_seq_length)
            if not windows:
                raise ValueError("Question exceeds the model token limit")
            vectors = self.model.encode(windows, normalize_embeddings=True)
            summed = [0.0] * DIMENSION
            for vec in vectors:
                vals = [float(v) for v in vec]
                if len(vals) != DIMENSION or not all(map(math.isfinite, vals)):
                    raise ValueError("Invalid embedding")
                for i, v in enumerate(vals):
                    summed[i] += v
            norm = math.sqrt(sum(v * v for v in summed))
            if norm == 0.0 or not math.isfinite(norm):
                raise ValueError("Invalid embedding")
            embedding = [v / norm for v in summed]

        vector = vector_literal(embedding)
        return self.retrieve(vector, limit, category, city, near, min_score, documentary_bonus,
                             question if match_names else "")

    def retrieve(self, vector, limit, category, city, near, min_score, documentary_bonus, question=""):
        filters = ["s.model = %s", "s.revision = %s"]
        params = [vector, MODEL, REVISION]
        if category:
            filters.append("s.metadata->>'category' = %s")
            params.append(category)
        if city:
            filters.append("lower(s.metadata->>'city') = lower(%s)")
            params.append(city)
        if near is not None:
            lat, lon, meters = near
            if not (-90 <= lat <= 90 and -180 <= lon <= 180 and 0 <= meters < math.inf):
                raise ValueError("Invalid latitude, longitude or radius")
            filters.append("ST_DWithin(p.location, ST_SetSRID(ST_MakePoint(%s,%s),4326)::geography,%s)")
            params.extend((lon, lat, meters))
        query = f"""
            WITH scores AS (
                SELECT s.place_id, s.passage_no, s.indexed_text, s.metadata,
                       1 - (s.embedding <=> %s::vector) AS score
                FROM rag.semantic_passages s JOIN public.tourist_places p ON p.id = s.place_id
                WHERE {' AND '.join(filters)}
            ), best AS (
                SELECT DISTINCT ON (place_id) * FROM scores WHERE score >= %s
                ORDER BY place_id, score DESC, passage_no
            )
            SELECT place_id, indexed_text, metadata, score FROM best
            ORDER BY score + CASE WHEN metadata->>'documentary_status' = 'place_documented'
                                   THEN %s ELSE 0 END
                + CASE WHEN nullif(%s, '') IS NOT NULL AND EXISTS (
                    SELECT 1 FROM regexp_matches(metadata->>'name',
                        '[؀-ۿ]+(?: [؀-ۿ]+)*|[A-Za-zÀ-ÖØ-öø-ÿ]+(?: [A-Za-zÀ-ÖØ-öø-ÿ]+)*', 'g') alias
                    WHERE strpos(' ' || lower(regexp_replace(%s, '[[:punct:]،؟]+', ' ', 'g')) || ' ',
                                 ' ' || lower(alias[1]) || ' ') > 0
                      AND (strpos(alias[1], ' ') > 0
                           OR (char_length(alias[1]) >= 5
                               AND lower(alias[1]) NOT IN (
                                 'maroc', 'morocco', 'plage', 'beach', 'jardin', 'garden',
                                 'musée', 'musee', 'museum', 'palais', 'palace', 'mosquée', 'mosquee', 'mosque',
                                 'kasbah', 'médina', 'medina', 'source', 'porte', 'parc', 'park', 'montagne', 'mountain'
                               )))
                ) THEN 0.16 ELSE 0 END DESC, place_id
            LIMIT %s
        """
        with self.connection.cursor() as cursor:
            cursor.execute(query, (*params, min_score, documentary_bonus, question, question, limit))
            return [{**metadata, "place_id": pid, "passage": passage, "score": score}
                    for pid, passage, metadata, score in cursor.fetchall()]
