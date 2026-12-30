BEGIN;

INSERT INTO place_categories (name) VALUES
  ('Attraction touristique'), ('Château / fortification'), ('Galerie d''art'),
  ('Jardin'), ('Montagne'), ('Monument historique'), ('Musée'), ('Parc'),
  ('Plage'), ('Point de vue'), ('Porte historique'), ('Site archéologique')
ON CONFLICT (name) DO NOTHING;

INSERT INTO cities (region_id, name)
SELECT NULL, value FROM unnest(ARRAY['Agadir','Casablanca','Fès','Marrakech','Meknès','Rabat','Tanger']) value
WHERE NOT EXISTS (SELECT 1 FROM cities WHERE cities.name=value);

CREATE TABLE IF NOT EXISTS government_travel_agencies_xls (
  id BIGSERIAL PRIMARY KEY, city_or_province TEXT, name TEXT NOT NULL, address TEXT,
  phone TEXT, fax TEXT, source_file TEXT NOT NULL, same_name_in_first_directory BOOLEAN,
  same_name_and_location BOOLEAN, created_at TIMESTAMPTZ DEFAULT NOW(),
  UNIQUE NULLS NOT DISTINCT (source_file, name, city_or_province, address, phone, fax)
);

CREATE TABLE IF NOT EXISTS government_tourist_guides_stats (
  id BIGSERIAL PRIMARY KEY, city TEXT NOT NULL, category TEXT NOT NULL,
  working_language TEXT NOT NULL, guide_count INTEGER NOT NULL CHECK (guide_count > 0),
  source_file TEXT NOT NULL, created_at TIMESTAMPTZ DEFAULT NOW(),
  UNIQUE (city, category, working_language, source_file)
);

COMMIT;
