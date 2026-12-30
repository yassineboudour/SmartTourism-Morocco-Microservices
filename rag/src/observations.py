"""Join bounded OSM observations without changing the original documentary text."""
import re
from collections import Counter
from datetime import datetime

ALLOWED = {
    "access": {"yes", "no", "private", "permissive"},
    "wheelchair": {"yes", "no", "limited"},
    "toilets:wheelchair": {"yes", "no"},
    "fee": {"yes", "no"},
}


def observations(corpus, extract):
    date = datetime.fromisoformat(extract["extracted_at"]).date().isoformat()
    rows = extract["places"]
    ids = Counter(row["place_id"] for row in rows)
    refs = Counter(row["external_id"] for row in rows)
    catalogue = {place["place_id"]: place for place in corpus["places"]}
    result = {}
    for row in rows:
        pid, ref = row["place_id"], row["external_id"]
        place = catalogue.get(pid)
        if not place or ids[pid] != 1 or refs[ref] != 1 or place["external_id"] != ref:
            continue
        if not re.fullmatch(r"(node|way|relation)/[1-9][0-9]*", ref or ""):
            continue
        if "obsolete_osm_reference" in place["quality_flags"]:
            continue
        facts = [{"key": key, "value": row["tags"][key]} for key, allowed in ALLOWED.items()
                 if row["tags"].get(key) in allowed]
        if facts:
            result[pid] = dict(facts=facts, extracted=date, url=f"https://www.openstreetmap.org/{ref}")
    return result
