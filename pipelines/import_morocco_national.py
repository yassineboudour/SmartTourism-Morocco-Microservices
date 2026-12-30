import csv
import json
import math
from pathlib import Path
import os

import psycopg

CSV_PATH = Path("data/processed/morocco_tourist_catalog.csv")
CORPUS_PATH = Path("rag/data/processed/national_tourism_corpus_documentary.json")
BACKUP = Path(
    os.environ["OSM_BACKUP_PATH"]
    if "OSM_BACKUP_PATH" in os.environ
    else "database/backups/smarttourism_before_national_import.dump"
)

DB = {
    "host": os.getenv("DB_HOST", "localhost"),
    "port": int(os.getenv("DB_PORT", "5433")),
    "dbname": os.getenv("DB_NAME", "smarttourism"),
    "user": os.getenv("DB_USER", "smarttourism"),
    "password": os.environ["DB_PASSWORD"],
}


def main():
    if not CSV_PATH.is_file():
        raise FileNotFoundError(CSV_PATH)

    with CSV_PATH.open(encoding="utf-8", newline="") as file:
        places = list(csv.DictReader(file))

    ids = [row["external_id"] for row in places]

    if len(ids) != len(set(ids)):
        raise ValueError("Doublons d'identifiants dans le CSV")

    print("=== IMPORT NATIONAL MAROC ===")
    print("Lieux à examiner :", len(places))

    inserted = 0
    skipped = 0

    with psycopg.connect(**DB) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM tourist_places")
            existing = cur.fetchone()[0]
            # A clean installation must use the same IDs as ML and RAG.
            canonical = {row['external_id']: row['place_id'] for row in
                         json.loads(CORPUS_PATH.read_text(encoding='utf-8'))['places']}
            if not existing and (set(canonical) != set(ids) or len(set(canonical.values())) != len(ids)):
                raise ValueError("Le catalogue et le corpus ne partagent pas les mêmes identifiants.")
            if existing and (not BACKUP.is_file() or BACKUP.stat().st_size < 1000):
                raise RuntimeError("Une sauvegarde PostgreSQL vérifiable est obligatoire avant un import non vide.")
            cur.execute(
                "SELECT id, name FROM place_categories"
            )

            categories = {
                name: category_id
                for category_id, name in cur.fetchall()
            }

            # Vérifier toutes les lignes avant insertion
            prepared = []

            for row in places:
                category = row["category"].strip()
                external_id = row["external_id"].strip()
                name = row["name"].strip()
                source = row["source"].strip()

                if category not in categories:
                    raise ValueError(
                        f"Catégorie inconnue : {category}"
                    )

                if not external_id or not name or not source:
                    raise ValueError("Champ obligatoire manquant")

                lat = float(row["latitude"])
                lon = float(row["longitude"])

                if (
                    not math.isfinite(lat)
                    or not math.isfinite(lon)
                    or not (-90 <= lat <= 90)
                    or not (-180 <= lon <= 180)
                ):
                    raise ValueError(
                        f"Coordonnées invalides : {external_id}"
                    )

                prepared.append((
                    categories[category],
                    name,
                    lat,
                    lon,
                    source,
                    external_id,
                ))

            print("Validation des données : OK")

            for category_id, name, lat, lon, source, osm_id in prepared:
                if not existing:
                    cur.execute("""INSERT INTO tourist_places
                        (id, category_id, name, latitude, longitude, location, source, external_id)
                        VALUES (%s,%s,%s,%s,%s,ST_SetSRID(ST_MakePoint(%s,%s),4326)::geography,%s,%s)""",
                        (canonical[osm_id], category_id, name, lat, lon, lon, lat, source, osm_id))
                    inserted += 1
                    continue
                cur.execute(
                    """
                    INSERT INTO tourist_places (
                        category_id,
                        name,
                        latitude,
                        longitude,
                        location,
                        source,
                        external_id
                    )
                    VALUES (
                        %s,
                        %s,
                        %s,
                        %s,
                        ST_SetSRID(
                            ST_MakePoint(%s, %s), 4326
                        )::geography,
                        %s,
                        %s
                    )
                    ON CONFLICT (source, external_id)
                    WHERE external_id IS NOT NULL
                    DO NOTHING
                    RETURNING id
                    """,
                    (
                        category_id,
                        name,
                        lat,
                        lon,
                        lon,
                        lat,
                        source,
                        osm_id,
                    ),
                )

                if cur.fetchone() is not None:
                    inserted += 1
                else:
                    skipped += 1

            if not existing:
                cur.execute("SELECT setval(pg_get_serial_sequence('tourist_places','id'), (SELECT max(id) FROM tourist_places))")
            cur.execute("SELECT COUNT(*) FROM tourist_places")
            total = cur.fetchone()[0]

        # Transaction validée uniquement si tout a réussi
        conn.commit()

    print("\n=== RÉSULTATS IMPORTATION ===")
    print("Nouveaux lieux insérés :", inserted)
    print("Lieux déjà existants :", skipped)
    print("Total PostgreSQL :", total)
    print("Importation terminée avec succès.")


if __name__ == "__main__":
    main()
