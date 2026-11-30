-- TASK-CRE-31 evidence queries (read-only). Run: psql -f sql/evidence_queries.sql
\pset pager off
\echo '== 1. Row counts =='
SELECT count(*) AS staged_rows FROM iris_staging.spatial_bplan_staging;
SELECT ingest_run_id, count(*) AS rejects, string_agg(DISTINCT reason, ' | ') AS reasons
FROM iris_staging.spatial_bplan_staging_rejects GROUP BY ingest_run_id ORDER BY min(rejected_at);

\echo '== 2. CRS and geometry validity =='
SELECT ST_SRID(geom) AS srid, GeometryType(geom) AS geom_type, count(*) AS n,
       sum(CASE WHEN ST_IsValid(geom) THEN 0 ELSE 1 END) AS invalid,
       sum(CASE WHEN geom_was_repaired THEN 1 ELSE 0 END) AS repaired
FROM iris_staging.spatial_bplan_staging GROUP BY 1, 2;

\echo '== 3. Idempotency: no duplicate keys, rows untouched by re-runs =='
SELECT count(*) AS rows, count(DISTINCT stable_key) AS distinct_keys,
       count(*) FILTER (WHERE updated_at > first_loaded_at) AS rows_changed_after_first_load
FROM iris_staging.spatial_bplan_staging;

\echo '== 4. Output sample / schema mapping =='
SELECT source_feature_id, plan_number, legal_status, is_legally_binding, zoning_category,
       grz, grz_min, gfz, bmz, max_storeys, max_height_m, height_reference,
       round(area_m2) AS area_m2, source_srs
FROM iris_staging.spatial_bplan_staging ORDER BY source_feature_id;

\echo '== 5. Validation issues per feature =='
SELECT source_feature_id, jsonb_array_elements_text(validation_issues) AS issue
FROM iris_staging.spatial_bplan_staging ORDER BY 1;

\echo '== 6. Staging-only writes: tables touched outside iris_staging (expect none) =='
SELECT schemaname, relname, n_tup_ins, n_tup_upd
FROM pg_stat_user_tables
WHERE schemaname <> 'iris_staging' AND (n_tup_ins > 0 OR n_tup_upd > 0)
  AND schemaname NOT IN ('tiger', 'topology');

\echo '== 7. Example use: unused GRZ building rights hint (illustrative only) =='
SELECT source_feature_id, zoning_category, grz,
       round(area_m2 * grz) AS max_footprint_m2
FROM iris_staging.spatial_bplan_staging WHERE grz IS NOT NULL ORDER BY 1;
