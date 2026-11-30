# Limitations and assumptions — TASK-CRE-31

## Source and access

The endpoint listed in the assignment (`https://www.geodatenportal.sachsen-anhalt.de/gfds/wfs/xplanung`) was not reachable during development. The project therefore uses the alternative Saxony-Anhalt XPlanSyn WFS endpoint configured in `config.py`:

`https://xplan2.geodatenportal.sachsen-anhalt.de/xplansyn-wfs/services/xplansynwfs`

A successful live run against this configured endpoint is recorded in `docs/evidence/live\_run1.txt`. The endpoint and its available data were verified at the time of that run; future availability and access conditions are not guaranteed. 

The implementation requests `xplan:BP\_Plan` and `xplan:BP\_BaugebietsTeilFlaeche`. WFS behaviour, schema and feature counts may change as the source is updated.

## Data and processing assumptions

* Source attributes and structures are interpreted according to the XPlanung schema supported by the parser.
* Feature identifiers are expected to remain stable across source deliveries. Where an identifier is unavailable, the configured fallback key is used; this should be reviewed if the source changes its identifiers.
* For GRZ/GFZ ranges, the upper value is used as the primary value and the lower value is retained separately where available.
* Plausibility thresholds(GRZ ≤ 1, GFZ ≤ 10, BMZ ≤ 20) are validation checks only; they are not legal limits or a substitute for checking the applicable planning law.
* Unknown or missing source values are left unset and recorded as validation issues rather than inferred.
* The included test fixture is synthetic; it does not contain real client portfolio information.

## Schema and environment

The project creates or uses `iris\_staging.spatial\_bplan\_staging` and a corresponding rejects table. The project is designed to restrict writes to the `iris\_staging` schema. Tests that require PostgreSQL/PostGIS need a configured `DB\_URI` and running database. Unit tests can run without a live database.

## Data licence and attribution

The licence and reuse terms for the specific WFS endpoint used in this project were not independently confirmed. Do not assume that general state geodata licensing automatically applies to this particular service.

## Analytical limitations

The extracted GRZ, GFZ, BMZ, height and storey values describe plan provisions; they do not by themselves establish buildable rights or property value. Further review may be required for building envelopes, the applicable BauNVO version, ancillary areas, easements, monument protection, building regulations, subsequent plan amendments and parcel/building data.

The dataset contains planning areas, not cadastral parcels. Parcel-level assessment requires matching with appropriate cadastral and building datasets. Areas without a binding development plan are outside the scope of this ingestion.

This project does not calculate ImmoWertV market value, highest-and-best-use value, or investment returns. It provides data that may support a later assessment.

## Scope not covered

* No scheduled orchestration or production monitoring is included; the CLI can be scheduled externally.
* Curved geometry handling is limited; unsupported curve geometries may be rejected.
* The recorded live run is evidence of a successful execution, not a performance benchmark or guarantee of complete source coverage.

