"""Compute catalogue-to-commune assignments with PostGIS and an existing OSM extract.

Only temporary SQL tables are used. The resulting CSV is a reproducible,
small derived dataset with OSM relation provenance (ODbL).
"""
import csv
import json
from pathlib import Path

import osmium
import psycopg
from shapely import wkb

ROOT = Path(__file__).resolve().parents[1]
PBF = ROOT / 'data/raw/morocco/morocco-latest.osm.pbf'
OUTPUT = ROOT / 'data/processed/morocco_commune_assignments.csv'
CORPUS = ROOT / 'rag/data/processed/national_tourism_corpus_documentary.json'

# Normalize urban enclave communes so major monuments remain linked to their host city.
COMMUNE_NORMALIZATION = {
    'Al Machouar Stinia': ('Meknès', 'مكناس', 2561177),
}
EXCLUDED_FALLBACK_COMMUNES = ('Ceuta', 'Melilla')
COASTAL_FALLBACK_METERS = 2000


class Boundaries(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.factory = osmium.geom.WKBFactory()
        self.rows = []

    def area(self, area):
        tags = area.tags
        if area.from_way() or tags.get('boundary') != 'administrative' or tags.get('admin_level') != '8':
            return
        name = tags.get('name:fr') or tags.get('name')
        if not name:
            return
        try:
            geometry = wkb.loads(self.factory.create_multipolygon(area), hex=True)
        except (RuntimeError, ValueError):
            return
        if geometry.is_empty or not geometry.is_valid:
            return
        self.rows.append((area.orig_id(), name, tags.get('name:ar') or '', geometry.wkb))


def normalize_assignment(place_id: int, commune: str, name_ar: str, osm_relation_id: int):
    if commune in COMMUNE_NORMALIZATION:
        commune, name_ar, osm_relation_id = COMMUNE_NORMALIZATION[commune]
    return (place_id, commune, name_ar, osm_relation_id)


def main():
    boundaries = Boundaries()
    boundaries.apply_file(str(PBF), locations=True)
    places = json.loads(CORPUS.read_text(encoding='utf-8'))['places']
    with psycopg.connect() as conn:
        with conn.cursor() as cur:
            cur.execute('CREATE TEMP TABLE commune_boundary (osm_id bigint, name text, arabic text, geom geometry(MultiPolygon,4326))')
            cur.executemany('INSERT INTO commune_boundary VALUES (%s,%s,%s,ST_Multi(ST_GeomFromWKB(%s,4326)))', boundaries.rows)
            cur.execute('CREATE INDEX ON commune_boundary USING gist(geom)')
            cur.execute('CREATE TEMP TABLE catalogue_point (id int, geom geometry(Point,4326))')
            cur.executemany('INSERT INTO catalogue_point VALUES (%s, ST_SetSRID(ST_MakePoint(%s,%s),4326))',
                            [(p['place_id'], p['longitude'], p['latitude']) for p in places])
            cur.execute('''
                WITH covered AS (
                    SELECT DISTINCT ON (p.id) p.id, b.name, b.arabic, b.osm_id
                    FROM catalogue_point p
                    JOIN commune_boundary b ON ST_Covers(b.geom, p.geom)
                    ORDER BY p.id, ST_Area(b.geom::geography), b.osm_id
                ),
                coastal_fallback AS (
                    SELECT DISTINCT ON (p.id) p.id, b.name, b.arabic, b.osm_id
                    FROM catalogue_point p
                    JOIN commune_boundary b
                      ON b.name <> ALL(%s)
                     AND ST_DWithin(b.geom::geography, p.geom::geography, %s)
                    WHERE NOT EXISTS (SELECT 1 FROM covered c WHERE c.id = p.id)
                    ORDER BY p.id, ST_Distance(b.geom::geography, p.geom::geography), ST_Area(b.geom::geography), b.osm_id
                )
                SELECT id, name, arabic, osm_id FROM covered
                UNION ALL
                SELECT id, name, arabic, osm_id FROM coastal_fallback
                ORDER BY id
            ''', (list(EXCLUDED_FALLBACK_COMMUNES), COASTAL_FALLBACK_METERS))
            rows = [normalize_assignment(*row) for row in cur.fetchall()]
    temporary = OUTPUT.with_suffix('.tmp')
    with temporary.open('w', encoding='utf-8', newline='') as output:
        writer = csv.writer(output, lineterminator='\n')
        writer.writerow(['place_id', 'commune', 'name_ar', 'osm_relation_id'])
        writer.writerows(rows)
    temporary.replace(OUTPUT)
    print(f'{len(boundaries.rows)} limites valides, {len(rows)}/{len(places)} lieux attribués')


if __name__ == '__main__':
    main()
