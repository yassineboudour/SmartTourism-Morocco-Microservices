CREATE TABLE IF NOT EXISTS government_tourism_statistics (
    id BIGSERIAL PRIMARY KEY,

    indicator VARCHAR(120) NOT NULL,
    dimension_value TEXT,

    year INTEGER,
    period VARCHAR(30),

    value NUMERIC NOT NULL,
    unit VARCHAR(50),

    is_aggregate BOOLEAN NOT NULL DEFAULT FALSE,
    source_file TEXT NOT NULL,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT valid_statistical_date CHECK (
        (year IS NOT NULL AND period IS NULL)
        OR
        (year IS NULL AND period IS NOT NULL)
    )
);

CREATE UNIQUE INDEX IF NOT EXISTS
    idx_government_stats_unique
ON government_tourism_statistics (
    indicator,
    COALESCE(dimension_value, ''),
    COALESCE(year, -1),
    COALESCE(period, ''),
    source_file
);

CREATE INDEX IF NOT EXISTS
    idx_government_stats_indicator
ON government_tourism_statistics (indicator);

CREATE INDEX IF NOT EXISTS
    idx_government_stats_year
ON government_tourism_statistics (year);
