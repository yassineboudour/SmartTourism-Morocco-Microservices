CREATE TABLE IF NOT EXISTS government_hotels (
    id BIGSERIAL PRIMARY KEY,
    province TEXT,
    name TEXT NOT NULL,
    classification TEXT,
    email TEXT,
    phone TEXT,
    fax TEXT,
    address TEXT,
    reference_year INTEGER NOT NULL,
    source_file TEXT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS government_travel_agencies (
    id BIGSERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    address TEXT NOT NULL,
    city TEXT NOT NULL,
    contact_details TEXT,
    approval TEXT,
    recorded_year TEXT,
    source_file TEXT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_government_hotels_unique
ON government_hotels (
    md5(
        COALESCE(province, '') || '|' || name || '|' ||
        COALESCE(classification, '') || '|' || COALESCE(email, '') || '|' ||
        COALESCE(phone, '') || '|' || COALESCE(fax, '') || '|' ||
        COALESCE(address, '') || '|' || reference_year::text || '|' || source_file
    )
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_government_agencies_unique
ON government_travel_agencies (
    md5(
        name || '|' || address || '|' || city || '|' ||
        COALESCE(contact_details, '') || '|' || COALESCE(approval, '') || '|' ||
        COALESCE(recorded_year, '') || '|' || source_file
    )
);
