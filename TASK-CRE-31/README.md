# TASK-CRE-31 — XPlanung B-Plan Ingestion (Saxony-Anhalt)

A Python ingestion pipeline for Saxony-Anhalt development-plan zoning data. It extracts zoning attributes and plan status, validates and normalises geometries, and loads records into the isolated PostGIS staging table `iris\\\_staging.spatial\\\_bplan\\\_staging` (EPSG:25832).

## What it does

* Retrieves XPlanung features through a paginated WFS client.
* Extracts zoning category, GRZ, GFZ, BMZ, permitted use, plan status, storeys and building height where available.
* Checks source CRS, reprojects to EPSG:25832 and repairs invalid polygon geometries where possible.
* Uses stable identifiers and content hashes for idempotent inserts and updates.
* Records rejected features and validation issues for review.
* Restricts database writes to the `iris\\\_staging` schema.

## Quick start

Requirements: Docker and Docker Compose v2.

```bash
cp .env.example .env
# Set DB\\\_URI and any required WFS credentials in .env
./scripts/smoke\\\_test.sh
```

The smoke-test script builds the containers, runs the tests and exercises the fixture load, including a second run to check idempotency. On Windows, run it from Git Bash or WSL.



Exit codes: `0` ok · `1` unexpected error · `2` configuration error (e.g. missing `DB\\\_URI`, non-staging target) · `3` some rows failed at DB level.



For live ingestion, run the container without `--input`. Configure the source URL and any credentials through environment variables. See [LIMITATIONS.md](LIMITATIONS.md) for source-access notes.





## Windows CMD: live execution and evidence collection

The following sequence documents the Windows CMD workflow used for the live checks. Run it from the project root (the folder containing `Dockerfile` and `docker-compose.yml`). It uses Windows CMD syntax, including `if exist`, `findstr`, and Windows-style paths.

### Step 0 — Check the project and source files

```cmd
docker info >nul 2>\\\&1 \\\&\\\& echo OK Docker running || echo FAIL Docker not running
if exist Dockerfile (echo OK project folder) else (echo FAIL wrong folder)
if not exist .env copy .env.example .env
findstr /C:"skip XML comments" src\\\\bplan\\\_ingest\\\\parser.py >nul \\\&\\\& echo OK parser.py || echo FAIL old parser.py
findstr /C:"count\\\_features" src\\\\bplan\\\_ingest\\\\wfs\\\_client.py >nul \\\&\\\& echo OK wfs\\\_client.py || echo FAIL old wfs\\\_client.py
findstr /C:"xplansyn" src\\\\bplan\\\_ingest\\\\config.py >nul \\\&\\\& echo OK config.py || echo FAIL old config.py
findstr /C:"BUILDING\\\_HEIGHT\\\_POINTS" src\\\\bplan\\\_ingest\\\\codelists.py >nul \\\&\\\& echo OK codelists.py || echo FAIL old codelists.py
if not exist docs\\\\evidence mkdir docs\\\\evidence
```

The source-file checks look for implementation markers expected by this project version. A `FAIL` result means the relevant file should be checked before proceeding.

### Step 1 — Build the image and start a clean database

```
docker compose down -v
docker compose build
docker compose up -d --wait db
```

**Important:** `docker compose down -v` removes volumes associated with this Compose project, including the local database volume. Use it only when you intend to reset the local database and its data.

### Step 2 — Run the automated tests

```
docker compose run --rm --entrypoint pytest app -v > docs\\\\evidence\\\\pytest.txt 2>\\\&1
powershell -NoProfile -Command "Get-Content docs\\\\evidence\\\\pytest.txt -Tail 1"
```

The test log is saved to `docs/evidence/pytest.txt`. Check the full log for the pytest summary and confirm that tests passed with no failures. The final line alone may not contain the complete test summary in every pytest configuration.

### Step 3 — Live WFS dry-run, limited to 2,000 features

```
docker compose run --rm -e WFS\\\_MAX\\\_FEATURES=2000 app --dry-run > docs\\\\evidence\\\\live\\\_dry\\\_run.txt 2>\\\&1
findstr /C:"SUMMARY" docs\\\\evidence\\\\live\\\_dry\\\_run.txt
```

This exercises live WFS retrieval and processing with a feature cap. The `--dry-run` option is intended to prevent database writes. Review `docs/evidence/live\\\_dry\\\_run.txt` for the `SUMMARY` output and the actual `valid\\\_rows` count; the expected check is a count close to the configured limit, subject to source availability and validation.

### Step 4 — First full live load into the staging database

```
docker compose run --rm app --init-schema > docs\\\\evidence\\\\live\\\_run1.txt 2>\\\&1
findstr /C:"SUMMARY" docs\\\\evidence\\\\live\\\_run1.txt
```

This runs the live WFS ingestion and initializes the staging schema/tables if needed. The recorded live-run evidence described below reports 23,522 zoning-area records inserted. Counts can change if the source dataset changes.

### Step 5 — Second live load to check idempotency

```
docker compose run --rm app > docs\\\\evidence\\\\live\\\_run2.txt 2>\\\&1
findstr /C:"SUMMARY" docs\\\\evidence\\\\live\\\_run2.txt
```

The purpose of this second run is to check that processing the same source data again does not create duplicate records. The expected result for an unchanged source is `inserted: 0`, with existing records reported as unchanged. Confirm the actual result in `docs/evidence/live\\\_run2.txt` before reporting it as a verified outcome.

### Step 6 — Check that writes outside `iris\\\_staging` are refused

```
docker compose run --rm -e TARGET\\\_TABLE=iris\\\_core.spatial\\\_bplan app --dry-run > docs\\\\evidence\\\\guard.txt 2>\\\&1
findstr /C:"Refusing" docs\\\\evidence\\\\guard.txt
```

The expected safety message is:

```text
Refusing to write to 'iris\\\_core.spatial\\\_bplan'
```

This check exercises the staging-only target guard. Confirm the exact message in `docs/evidence/guard.txt`.

### Step 7 — Verify the database contents and save evidence

Run the following queries from Windows CMD:

```
REM Row counts and selected attribute coverage
docker compose exec -T db psql -U iris\\\_candidate -d iris -c "SELECT count(\\\*) AS rows\\\_loaded, count(\\\*) FILTER (WHERE is\\\_legally\\\_binding) AS legally\\\_binding, count(grz) AS with\\\_grz, count(gfz) AS with\\\_gfz, count(max\\\_height\\\_m) AS with\\\_height FROM iris\\\_staging.spatial\\\_bplan\\\_staging;"



**output:**
 rows\_loaded | legally\_binding | with\_grz | with\_gfz | with\_height

\-------------+-----------------+----------+----------+-------------

&#x20;      23522 |           23337 |    19757 |    11309 |        3490


REM Five example rows
docker compose exec -T db psql -U iris\\\_candidate -d iris -c "SELECT plan\\\_number, municipality\\\_name, zoning\\\_category, grz, gfz, bmz, max\\\_height\\\_m, legal\\\_status FROM iris\\\_staging.spatial\\\_bplan\\\_staging LIMIT 5;"


**output:**

&#x20;  plan\_number   |    municipality\_name    | zoning\_category |  grz  |  gfz  |  bmz   | max\_height\_m |  legal\_status

\-----------------+-------------------------+-----------------+-------+-------+--------+--------------+-----------------

&#x20;BP\_055          | Bernburg (Saale), Stadt | GE              | 1.000 |       | 10.000 |              | InkraftGetreten

&#x20;BP\_055          | Bernburg (Saale), Stadt | GE              | 1.000 |       | 10.000 |              | InkraftGetreten

&#x20;BP\_055          | Bernburg (Saale), Stadt | GE              | 1.000 |       | 10.000 |              | InkraftGetreten

&#x20;BP\_055          | Bernburg (Saale), Stadt | GE              | 0.850 |       |        |              | InkraftGetreten

&#x20;Schlaitz\_BP\_002 | Muldestausee            | WA              | 0.400 | 0.800 |        |              | InkraftGetreten

(5 rows)


REM Rejected features and reasons
docker compose exec -T db psql -U iris\\\_candidate -d iris -c "SELECT reason, count(\\\*) FROM iris\\\_staging.spatial\\\_bplan\\\_staging\\\_rejects GROUP BY reason ORDER BY 2 DESC;"



**output:**

reason | count

\--------+-------

(0 rows)

REM Full evidence report (CRS, validity, idempotency, staging-only)
docker compose exec -T db psql -U iris\\\_candidate -d iris < sql\\\\evidence\\\_queries.sql > docs\\\\evidence\\\\live\\\_evidence\\\_queries.txt
```

The first three commands print results in the terminal. The final command saves the SQL evidence-query output to `docs/evidence/live\\\_evidence\\\_queries.txt`. Review that file and the terminal output when preparing a run report.



## Configuration

|Variable|Default|Purpose|
|-|-|-|
|`DB\\\_URI`|– (required unless `--dry-run`)|Database connection string, e.g. `postgresql://user:pass@host:5432/db`; required for database loads|
|`TARGET\\\_TABLE`|`iris\\\_staging.spatial\\\_bplan\\\_staging`|Must be in schema `iris\\\_staging`, otherwise exit 2|
|`WFS\\\_URL`|`https://xplan2.geodatenportal.sachsen-anhalt.de/xplansyn-wfs/services/xplansynwfs`|Source endpoint|
|`WFS\\\_TYPENAMES`|`xplan:BP\\\_Plan,xplan:BP\\\_Bereich,xplan:BP\\\_BaugebietsTeilFlaeche`|Feature types to fetch|
|`WFS\\\_USER` / `WFS\\\_PASSWORD`|–|HTTP basic auth (service is access-protected)|
|`WFS\\\_PAGE\\\_SIZE`|`500`|`COUNT` per GetFeature request|
|`WFS\\\_MAX\\\_FEATURES`|unlimited|Cap for test runs|
|`WFS\\\_CONNECT\\\_TIMEOUT\\\_S` / `WFS\\\_READ\\\_TIMEOUT\\\_S`|`10` / `60`|Request timeouts|
|`WFS\\\_MAX\\\_RETRIES`|`5`|Retries for timeouts, 429, 5xx (exponential backoff, honours `Retry-After`)|
|`WFS\\\_MIN\\\_REQUEST\\\_INTERVAL\\\_S`|`0.5`|Simple rate limit between requests|



Defaults are defined in `src/bplan\\\_ingest/config.py`. Use `.env.example` as the template; do not commit `.env` or real credentials.

## Data and validation rules

* Features with missing or unrecognised CRS information are rejected rather than assigned an assumed CRS.
* Geometries are transformed to EPSG:25832, validated and repaired where possible. Empty or unusable geometries are rejected.
* Plausibility checks flag questionable zoning values; flagged values are not silently substituted.
* Source values are retained in `raw\\\_attributes` for traceability.
* Non-binding plans may be loaded and flagged; downstream analysis should filter using `is\\\_legally\\\_binding` as appropriate.



## Tests and sample data

The test suite includes parser, configuration, CRS, WFS-client and transformation tests, plus database integration tests when a PostGIS database is available. The XML fixture is synthetic and includes normal cases and validation edge cases.

The expected fixture outcome is documented in the test suite: 8 features processed, 5 loaded, 1 duplicate skipped and 2 rejected; one geometry repaired and one reprojected.



## Live data source

The live data used in this project was retrieved directly from the Saxony-Anhalt XPlanSyn Web Feature Service (WFS) endpoint:



Source URL:

https://xplan2.geodatenportal.sachsen-anhalt.de/xplansyn-wfs/services/xplansynwfs



This endpoint was used to retrieve real-world XPlanung development-plan (B-Plan) features for the live dry-run and full database ingestion. The WFS client retrieves the data using paginated GetFeature requests.



## Recorded live run

The included evidence records a successful live ingestion using the configured XPlanSyn WFS endpoint:

* 5,702 `BP\\\_Plan` features retrieved.
* 23,522 `BP\\\_BaugebietsTeilFlaeche` features retrieved.
* 23,522 zoning-area records inserted in that run.
* 0 updated, unchanged, rejected or failed in that run.

See `docs/evidence/live\\\_run1.txt` and the SQL evidence files for the recorded results. These are run-specific counts, not a guarantee that the source will return the same data in future runs.

### 

### Additional live checks

The Windows CMD workflow above also captures:

* A capped live dry-run using `WFS\\\_MAX\\\_FEATURES=2000`, with its summary saved in `docs/evidence/live\\\_dry\\\_run.txt`.
* A second live ingestion intended to demonstrate idempotency, with its summary saved in `docs/evidence/live\\\_run2.txt`.
* A staging-target guard test, with output saved in `docs/evidence/guard.txt`.
* Database verification output saved in `docs/evidence/live\\\_evidence\\\_queries.txt`.

For an auditable report, quote the actual counts and messages from these evidence files. The expected outcomes in the execution instructions are checks to perform, not independently verified results unless the corresponding log confirms them.

## 

## Project structure

```text
src/bplan\\\_ingest/   ingestion package
  \\\_\\\_main\\\_\\\_.py       CLI entry point
  config.py         env settings + iris\\\_staging guard
  wfs\\\_client.py     paging / retry / rate-limit WFS client
  parser.py         XPlanGML -> records (lxml only)
  codelists.py      XPlanung code lists (Rechtsstand, Art der baulichen Nutzung, heights)
  crs.py            srsName parsing, axis order
  geometry.py       shapely geometry, CRS check, reprojection, make\\\_valid
  transform.py      stable keys, content hash, rejects
  loader.py         idempotent PostGIS upsert + rejects
  pipeline.py       orchestration + summary counts

sql/                staging DDL and read-only evidence queries
tests/              automated tests and XML fixtures
docs/               schema mapping and execution evidence
Dockerfile          application image
docker-compose.yml  local PostGIS and app services
requirements.txt    Python dependencies
LIMITATIONS.md      source, data and analysis limitations
```

## Implementation notes

The client uses `requests` for explicit pagination, retry and timeout handling. Parsing is performed with `lxml`; spatial processing uses Shapely and pyproj. GeoPandas and OWSLib were not needed for this implementation.

The staging DDL is included in the repository.

