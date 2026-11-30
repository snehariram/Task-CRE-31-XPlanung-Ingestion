-- TASK-CRE-31
-- Writes are restricted to schema iris_staging.
-- Requires PostGIS 3.4

CREATE SCHEMA IF NOT EXISTS iris_staging;

CREATE TABLE IF NOT EXISTS iris_staging.spatial_bplan_staging (
    id                      bigserial PRIMARY KEY,
    -- identity / provenance
    stable_key              text        NOT NULL,   -- sha256(source_system|feature_type|gml:id)
    key_strategy            text        NOT NULL,   -- 'gml_id' or 'plan_number+geometry'
    source_system           text        NOT NULL,
    source_url              text,
    source_feature_type     text        NOT NULL,   -- BP_BaugebietsTeilFlaeche
    source_feature_id       text,                   -- gml:id as delivered
    source_srs              text        NOT NULL,   -- srsName as delivered (verified)
    -- plan context (from BP_Plan via BP_Bereich)
    plan_id                 text,
    plan_name               text,
    plan_number             text,
    municipality_name       text,
    municipality_key        text,                   -- AGS
    legal_status_code       text,                   -- BP_Rechtsstand code
    legal_status            text,
    is_legally_binding      boolean,                -- rechtsstand 4000/4500; NULL = unknown
    in_force_date           date,
    -- zoning (Art und Mass der baulichen Nutzung)
    land_use_general_code   text,
    land_use_general        text,
    land_use_specific_code  text,
    land_use_specific       text,
    zoning_category         text,                   -- BauNVO abbreviation, e.g. WA, MI, GE
    grz                     numeric(5,3),           -- GRZ, or GRZmax for ranges
    grz_min                 numeric(5,3),
    gfz                     numeric(6,3),           -- GFZ, or GFZmax for ranges
    gfz_min                 numeric(6,3),
    bmz                     numeric(6,3),
    max_storeys             smallint,
    max_height_m            numeric(7,2),           -- relative height only; never sea-level heights
    height_reference        text,                   -- e.g. FH (Firsthoehe)
    -- geometry
    geom                    geometry(MultiPolygon, 25832) NOT NULL,
    area_m2                 double precision,
    geom_was_repaired       boolean     NOT NULL DEFAULT false,
    -- quality / audit
    validation_issues       jsonb       NOT NULL DEFAULT '[]'::jsonb,
    raw_attributes          jsonb       NOT NULL DEFAULT '{}'::jsonb,
    content_hash            text        NOT NULL,
    ingest_run_id           uuid        NOT NULL,
    first_loaded_at         timestamptz NOT NULL DEFAULT now(),
    updated_at              timestamptz NOT NULL DEFAULT now(),

    CONSTRAINT uq_spatial_bplan_staging_key UNIQUE (stable_key),
    CONSTRAINT chk_geom_valid  CHECK (ST_IsValid(geom) AND NOT ST_IsEmpty(geom)),
    CONSTRAINT chk_grz_range   CHECK (grz IS NULL OR (grz > 0 AND grz <= 1)),
    CONSTRAINT chk_gfz_range   CHECK (gfz IS NULL OR (gfz > 0 AND gfz <= 10)),
    CONSTRAINT chk_bmz_range   CHECK (bmz IS NULL OR (bmz > 0 AND bmz <= 20))
);

CREATE INDEX IF NOT EXISTS ix_spatial_bplan_staging_geom
    ON iris_staging.spatial_bplan_staging USING gist (geom);
CREATE INDEX IF NOT EXISTS ix_spatial_bplan_staging_plan
    ON iris_staging.spatial_bplan_staging (plan_number);

-- Features that could not be loaded (empty/invalid geometry, unknown CRS, DB errors).
CREATE TABLE IF NOT EXISTS iris_staging.spatial_bplan_staging_rejects (
    id                  bigserial PRIMARY KEY,
    ingest_run_id       uuid        NOT NULL,
    source_feature_type text        NOT NULL,
    source_feature_id   text,
    reason              text        NOT NULL,
    raw_attributes      jsonb       NOT NULL DEFAULT '{}'::jsonb,
    rejected_at         timestamptz NOT NULL DEFAULT now()
);
