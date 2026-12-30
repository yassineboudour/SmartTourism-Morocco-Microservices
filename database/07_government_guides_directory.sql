-- Historical individual directory published by the Moroccan tourism ministry.
-- Absence from this dataset must never be interpreted as a current licence status.
CREATE TABLE IF NOT EXISTS government_tourist_guides (
    id BIGSERIAL PRIMARY KEY,
    last_name TEXT NOT NULL,
    first_name TEXT,
    city TEXT NOT NULL,
    category TEXT NOT NULL,
    working_language TEXT,
    source_file TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_government_guides_unique
ON government_tourist_guides (
    md5(last_name || '|' || COALESCE(first_name, '') || '|' || city || '|' || category ||
        '|' || COALESCE(working_language, '') || '|' || source_file)
);

CREATE INDEX IF NOT EXISTS idx_government_guides_city
ON government_tourist_guides (city);

CREATE INDEX IF NOT EXISTS idx_government_guides_category
ON government_tourist_guides (category);
