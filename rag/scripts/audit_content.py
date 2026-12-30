"""Produce documentary quality reports and a verified landmarks subset without modifying the index."""
import json
from collections import Counter
from pathlib import Path

from rag.src.documentary_quality import (
    _load_excluded_ids,
    audit_corpus_quality,
    build_trusted_landmarks_corpus,
)
from rag.src.national_enrichment import write_json_atomic

DATA = Path('rag/data/processed')
REPORTS = Path('rag/reports')


def build(rows, osm):
    by_id = {row['place_id']: row for row in osm}
    assert len(by_id) == len(osm)
    assert len({row['place_id'] for row in rows}) == len(rows)
    names = Counter(row['name'].strip().casefold() for row in rows)
    links = Counter(row['source_url'] for row in rows if row.get('source_url'))
    counts = Counter()
    queue = []
    for row in rows:
        item = by_id.get(row['place_id'])
        counts['shared_name_rows'] += names[row['name'].strip().casefold()] > 1
        counts['shared_url_rows'] += links[row.get('source_url')] > 1
        counts['short_under_100'] += len(row['description'].strip()) < 100
        if not item or item['external_id'] != row['external_id']:
            counts['unmatched'] += 1
            continue
        tags = item['tags']
        evidence = {key: tags[key] for key in ('name:ar', 'name:fr', 'name:en', 'wikidata',
                                                'wikipedia', 'wikimedia_commons') if tags.get(key)}
        if row['description_source'] == 'generated_factual' and evidence:
            counts.update(evidence.keys())
            queue.append(dict(place_id=row['place_id'], osm=row['external_id'], evidence=evidence,
                              category=row['category'], priority=0 if tags.get('historic') or
                              tags.get('tourism') == 'museum' else 1 if tags.get('natural') else 2))
    return dict(counts=counts, sources=Counter(row['description_source'] for row in rows),
                languages=Counter(s.get('language') for row in rows for s in row['sources'] if s.get('language')),
                review=sorted(queue, key=lambda r: (r['priority'], r['place_id'])))


if __name__ == '__main__':
    corpus = json.loads((DATA / 'national_tourism_corpus_documentary.json').read_text(encoding='utf-8'))
    osm = json.loads((DATA / 'national_osm_tags.json').read_text(encoding='utf-8'))
    report = build(corpus['places'], osm['places'])
    report['osm_date'] = osm['extracted_at']
    report['attribution'] = '© OpenStreetMap contributors, ODbL 1.0 https://www.openstreetmap.org/copyright'
    print(report['counts'], report['sources'], report['languages'], len(report['review']))
    write_json_atomic(Path('.cache/review.json'), report)

    excluded = _load_excluded_ids()
    quality_report = audit_corpus_quality(corpus['places'], excluded_ids=excluded)
    quality_report['osm_date'] = osm['extracted_at']
    quality_report['attribution'] = report['attribution']
    trusted_corpus = build_trusted_landmarks_corpus(corpus['places'])
    write_json_atomic(REPORTS / 'documentary_quality_report.json', quality_report)
    write_json_atomic(DATA / 'trusted_landmarks_corpus.json', trusted_corpus)
    print(
        f"Trusted landmarks corpus: {trusted_corpus['total_trusted_places']} places "
        f"({trusted_corpus['major_landmarks_trusted']} major landmarks), "
        f"external backlog: {trusted_corpus['external_enrichment_backlog_count']}."
    )
