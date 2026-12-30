-- SmartTourism Morocco
-- Atelier 04 : Schéma touristique national

-- 1. Provinces et préfectures
CREATE TABLE IF NOT EXISTS provinces (
    id SERIAL PRIMARY KEY,
    region_id INTEGER NOT NULL REFERENCES regions(id),
    name VARCHAR(150) NOT NULL,
    province_type VARCHAR(20) NOT NULL
        CHECK (province_type IN ('province', 'prefecture')),
    UNIQUE (region_id, name)
);

-- 2. Localités : villes, villages et communes
CREATE TABLE IF NOT EXISTS localities (
    id SERIAL PRIMARY KEY,
    province_id INTEGER REFERENCES provinces(id),
    name VARCHAR(150) NOT NULL,
    locality_type VARCHAR(30) NOT NULL
        CHECK (locality_type IN ('city', 'town', 'village', 'commune', 'other')),
    latitude DOUBLE PRECISION,
    longitude DOUBLE PRECISION,
    location GEOGRAPHY(POINT, 4326),
    CHECK (latitude IS NULL OR latitude BETWEEN -90 AND 90),
    CHECK (longitude IS NULL OR longitude BETWEEN -180 AND 180)
);

-- 3. Types d'activités touristiques
CREATE TABLE IF NOT EXISTS activities (
    id SERIAL PRIMARY KEY,
    name VARCHAR(150) NOT NULL UNIQUE,
    description TEXT
);

-- 4. Relation activités <-> lieux touristiques
CREATE TABLE IF NOT EXISTS activity_places (
    activity_id INTEGER NOT NULL REFERENCES activities(id),
    place_id INTEGER NOT NULL REFERENCES tourist_places(id),
    PRIMARY KEY (activity_id, place_id)
);

-- 5. Plusieurs catégories pour un lieu
CREATE TABLE IF NOT EXISTS place_category_links (
    place_id INTEGER NOT NULL REFERENCES tourist_places(id),
    category_id INTEGER NOT NULL REFERENCES place_categories(id),
    PRIMARY KEY (place_id, category_id)
);

-- 6. Sources des données
CREATE TABLE IF NOT EXISTS data_sources (
    id SERIAL PRIMARY KEY,
    name VARCHAR(150) NOT NULL UNIQUE,
    url TEXT,
    license VARCHAR(150),
    description TEXT
);

-- 7. Ajouter la relation vers les nouvelles localités
ALTER TABLE tourist_places
ADD COLUMN IF NOT EXISTS locality_id INTEGER
REFERENCES localities(id);

-- 8. Index pour les recherches
CREATE INDEX IF NOT EXISTS idx_localities_province
ON localities(province_id);

CREATE INDEX IF NOT EXISTS idx_localities_location
ON localities USING GIST(location);

CREATE INDEX IF NOT EXISTS idx_places_locality
ON tourist_places(locality_id);

-- 9. Conserver les catégories principales existantes
INSERT INTO place_category_links (place_id, category_id)
SELECT id, category_id
FROM tourist_places
WHERE category_id IS NOT NULL
ON CONFLICT DO NOTHING;
