"""Read only the indexed evidence for the already-ranked catalogue IDs."""
from rag.src.semantic import MODEL, REVISION


class TargetedRetrieval:
    def __init__(self, connection):
        self.connection = connection

    def fetch(self, ids):
        if not ids:
            return []
        with self.connection.cursor() as cursor:
            cursor.execute("""
                SELECT DISTINCT ON (s.place_id) s.place_id, s.indexed_text, s.metadata
                FROM rag.semantic_passages s
                WHERE s.model = %s AND s.revision = %s AND s.place_id = ANY(%s)
                ORDER BY s.place_id, s.passage_no
            """, (MODEL, REVISION, list(ids)))
            found = {pid: {**metadata, "place_id": pid, "passage": passage}
                     for pid, passage, metadata in cursor.fetchall()}
        return [found[pid] for pid in ids if pid in found]
