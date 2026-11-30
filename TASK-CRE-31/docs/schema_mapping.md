# Schema mapping – XPlanGML → `iris_staging.spatial_bplan_staging`

| Target column | Source (XPlanGML 5.x/6.0) | Rule |
|---|---|---|
| `stable_key` | `BP_BaugebietsTeilFlaeche/@gml:id` | sha256(source_system\|feature_type\|gml:id). Fallback without gml:id: plan number + geometry WKB (`key_strategy`) |
| `source_feature_id` | `@gml:id` | as delivered |
| `source_srs` | `gml:*/@srsName` (geometry or nearest ancestor) | required; reject if missing/unknown |
| `plan_id`, `plan_name`, `plan_number` | `BP_Plan/@gml:id`, `name`, `nummer` | via `gehoertZuBereich` → `BP_Bereich/gehoertZuPlan` (or `BP_Plan/bereich`) |
| `municipality_name`, `municipality_key` | `BP_Plan/gemeinde/XP_Gemeinde/gemeindeName`, `ags` | |
| `legal_status_code`, `legal_status` | `BP_Plan/rechtsstand` | code list `BP_Rechtsstand` |
| `is_legally_binding` | `BP_Plan/rechtsstand` | `4000`, `4500` → true; other code → false; missing → NULL |
| `in_force_date` | `BP_Plan/inkrafttretensDatum` | ISO date, else NULL + issue |
| `land_use_general_code` / `land_use_general` | `allgArtDerBaulNutzung` | `XP_AllgArtDerBaulNutzung` |
| `land_use_specific_code` / `land_use_specific` | `besondereArtDerBaulNutzung` | `XP_BesondereArtDerBaulNutzung` |
| `zoning_category` | derived | BauNVO abbreviation (WA, MI, GE, …), else general category |
| `grz`, `grz_min` | `GRZ` or `GRZmax`, `GRZmin` | decimal comma accepted; outside (0, 1] → NULL + issue |
| `gfz`, `gfz_min` | `GFZ` or `GFZmax`, `GFZmin` | outside (0, 10] → NULL + issue |
| `bmz` | `BMZ` | outside (0, 20] → NULL + issue |
| `max_storeys` | `Z` (or `Zmax`) | integer only |
| `max_height_m`, `height_reference` | `hoehenangabe/XP_Hoehenangabe/hMax` (`h`, `hZwingend`), `bezugspunkt` | relative heights only; absolute (`hoehenbezug` 1000/1100/1200) are not stored, issue logged; largest value if several |
| `geom` | `position` (Polygon, MultiSurface, Surface/PolygonPatch) | reprojected to 25832, `make_valid`, polygonal parts, `ST_Multi` |
| `area_m2` | derived | planar area in EPSG:25832 |
| `geom_was_repaired` | derived | true if `make_valid` changed the geometry |
| `validation_issues` | derived | JSON array of human-readable notes |
| `raw_attributes` | source values | original strings for audit |
| `content_hash` | derived | sha256 of all attributes + normalised WKB + source CRS |
| `ingest_run_id`, `first_loaded_at`, `updated_at` | run metadata | `updated_at` changes only when content changes |

Not ingested (out of scope for this task, available for extension): `GR`/`GF` absolute areas,
`bauweise`, `dachform`, `BP_UeberbaubareGrundstuecksFlaeche` (building windows), text regulations (`XP_TextAbschnitt`).
