import pytest

from rag.src.semantic import DIMENSION, passages, vector_literal


class WordTokenizer:
    def encode(self, text, *, truncation=False):
        return list(range(len(text.split()) + 2))


def test_long_description_chunks_preserve_text_and_limit():
    source = " ".join(f"mot{i}" for i in range(30))
    row = {"place_id": 1, "name": "Lieu", "category": "Musée", "description": source}
    tokenizer = WordTokenizer()
    pieces = list(passages(row, tokenizer, 10))
    assert len(pieces) > 1
    assert all(len(tokenizer.encode(p)) <= 10 for p in pieces)
    assert " ".join(p.removeprefix("Lieu — Musée. ") for p in pieces) == source


@pytest.mark.parametrize("bad", [[0] * DIMENSION, [1], [float("nan")] * DIMENSION,
                                [float("inf")] * DIMENSION])
def test_invalid_vectors_are_rejected(bad):
    with pytest.raises(ValueError, match="Invalid embedding"):
        vector_literal(bad)


def test_vector_serialization():
    assert len(vector_literal([1] * DIMENSION).strip("[]").split(",")) == DIMENSION


def test_retrieve_sql_guards_short_and_generic_single_word_aliases():
    from rag.src.semantic import SemanticSearch
    captured = {}

    class Cursor:
        def __enter__(self): return self
        def __exit__(self, *exc): pass
        def execute(self, sql, params):
            captured["sql"] = sql
        def fetchall(self): return []

    class Connection:
        def cursor(self): return Cursor()

    SemanticSearch(Connection(), None).retrieve(vector_literal([1] * DIMENSION), 5, None, None, None, 0.3, 0.015, "plage")
    assert "strpos(alias[1], ' ') > 0" in captured["sql"]
    assert "char_length(alias[1]) >= 5" in captured["sql"]
    assert "'plage'" in captured["sql"]
