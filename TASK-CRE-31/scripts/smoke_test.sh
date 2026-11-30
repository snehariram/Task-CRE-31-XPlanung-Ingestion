#!/usr/bin/env bash
# TASK-CRE-31 end-to-end smoke test. Produces evidence files in docs/evidence/.
set -euo pipefail
cd "$(dirname "$0")/.."

[ -f .env ] || cp .env.example .env
mkdir -p docs/evidence
set -a; source .env; set +a
export HOST_UID="$(id -u)"

echo "### 1. Build image and start PostGIS"
docker compose build
docker compose up -d --wait db

echo "### 2. Unit + integration tests"
docker compose run --rm --entrypoint pytest app -v 2>&1 | tee docs/evidence/pytest.log

echo "### 3. First load (creates staging tables)"
docker compose run --rm app --input tests/fixtures/lsa_bplan_wfs_sample.xml --init-schema \
  --output-sample /app/out/output_sample.jsonl 2>&1 | tee docs/evidence/run1.log

echo "### 4. Second load of the same data (must be a no-op)"
docker compose run --rm app --input tests/fixtures/lsa_bplan_wfs_sample.xml 2>&1 | tee docs/evidence/run2.log

echo "### 5. Error handling: staging guard and missing DB_URI"
docker compose run --rm -e TARGET_TABLE=iris_core.spatial_bplan app \
  --input tests/fixtures/lsa_bplan_wfs_sample.xml 2>&1 | tee docs/evidence/guard.log || true
docker compose run --rm -e DB_URI= app \
  --input tests/fixtures/lsa_bplan_wfs_sample.xml 2>&1 | tee -a docs/evidence/guard.log || true

echo "### 6. Live WFS reachability check (expected to fail without credentials)"
docker compose run --rm app --dry-run 2>&1 | tail -5 | tee docs/evidence/live_wfs_attempt.log || true

echo "### 7. Evidence queries"
docker compose exec -T db psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  < sql/evidence_queries.sql | tee docs/evidence/evidence_queries.txt

grep -h "SUMMARY" docs/evidence/run1.log docs/evidence/run2.log
echo "Done. Evidence written to docs/evidence/"
