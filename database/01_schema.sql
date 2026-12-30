-- Activer PostGIS
CREATE EXTENSION IF NOT EXISTS postgis;

-- 1. Régions
CREATE TABLE IF NOT EXISTS regions (
    id SERIAL PRIMARY KEY,
    name VARCHAR(150) NOT NULL UNIQUE
);

-- 2. Villes et localités
CREATE TABLE IF NOT EXISTS cities (
    id SERIAL PRIMARY KEY,
    region_id INTEGER REFERENCES regions(id),
    name VARCHAR(150) NOT NULL,
    UNIQUE (region_id, name)
);

-- 3. Catégories touristiques
CREATE TABLE IF NOT EXISTS place_categories (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL UNIQUE
);

-- 4. Lieux touristiques
CREATE TABLE IF NOT EXISTS tourist_places (
    id SERIAL PRIMARY KEY,
    city_id INTEGER REFERENCES cities(id),
    category_id INTEGER REFERENCES place_categories(id),
    name VARCHAR(255) NOT NULL,
    description TEXT,
    latitude DOUBLE PRECISION,
    longitude DOUBLE PRECISION,
    location GEOGRAPHY(POINT, 4326),
    source VARCHAR(100),
    external_id VARCHAR(150),
    created_at TIMESTAMPTZ DEFAULT NOW(),
    CHECK (latitude BETWEEN -90 AND 90),
    CHECK (longitude BETWEEN -180 AND 180)
);

-- Index géographique pour les recherches de proximité
CREATE INDEX IF NOT EXISTS idx_places_location
ON tourist_places USING GIST (location);

-- Required by every idempotent OSM importer.
CREATE UNIQUE INDEX IF NOT EXISTS idx_places_source_external_unique
ON tourist_places (source, external_id)
WHERE external_id IS NOT NULL;
