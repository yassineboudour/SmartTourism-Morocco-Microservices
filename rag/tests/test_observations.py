from rag.src.observations import observations


def test_join_skips_duplicates_mismatches_obsolete_and_unlisted_values():
    place = dict(place_id=2, external_id="node/123", quality_flags=[])
    record = dict(place_id=2, external_id="node/123", tags={"fee": "no", "access": "maybe"})
    corpus = {"places": [place]}
    extract = {"extracted_at": "2026-11-02T13:55:00Z", "places": [record]}
    assert observations(corpus, extract)[2]["facts"] == [{"key": "fee", "value": "no"}]
    assert not observations(corpus, {**extract, "places": [record, record]})
    place["quality_flags"] = ["obsolete_osm_reference"]
    assert not observations(corpus, extract)
    place.update(quality_flags=[], external_id="way/123")
    assert not observations(corpus, extract)
