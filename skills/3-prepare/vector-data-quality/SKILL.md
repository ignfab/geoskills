---
name: vector-data-quality
description: "Audits and repairs vector geospatial data quality with GeoPandas, Shapely and GDAL: invalid or empty geometries, self-intersections, gaps and overlaps between polygons (coverage topology), slivers, duplicate features, missing identifiers, schema issues, implausible extents and geometry-type changes after repair. Use when the user wants to check the quality of a vector layer, validate, clean or repair it, fix invalid geometries, check that parcels or administrative units neither overlap nor leave gaps, remove duplicates, or diagnose a TopologyException."
license: MIT
---

# Vector data quality

Audit and repair vector data before joins, overlays, statistics or publication. Keep the
original file unchanged, record each decision, and validate the repaired output.

Use `geopandas-vector-analysis` for general vector processing and `crs-reprojection-france` when the
problem is a missing, wrong or unsuitable CRS rather than bad geometry.

## MCP servers

Optional. For a layer already in a connected PostGIS database (a server whose name or
tools mention `postgis`, `postgres` or `sql`), read the server's tool list and schemas,
then audit there first: geometry/SRID metadata, nulls, empties,
`ST_IsValid`/`ST_IsValidReason` and duplicate IDs. Bound exploratory queries with `LIMIT`.
Run read-only queries: `SELECT` without `INTO`, and no function that changes data, schema or SRID.

Database repairs require an explicit request and a new, unused table, followed by a
repeat audit; never drop, replace, alter or update an existing table. Coverage checks
use the file workflow. Without such a server, or when a query fails, ask for an export
and use that workflow; never ask for database credentials or retrieve them from files or
the environment to connect another way.
Never install, configure or start an MCP server yourself.

## Prerequisites

- **GeoPandas ≥ 1.0** and **Shapely ≥ 2.0** for the Python workflow; **GeoPandas ≥ 1.1**
  with **Shapely ≥ 2.1** for coverage checks and `make_valid(method=...)`.
- **GDAL ≥ 3.1** for the optional `ogr2ogr -makevalid` CLI workflow; **GDAL ≥ 3.12** for
  `gdal vector check-geometry`, `check-coverage` and `make-valid`.
- Check existing versions; if a tool is missing, give the user the install command but do
  not install it or run interactive setup yourself.

Choose the Python or CLI route for the requested checks; do not require both.
User-run base Python command: `python3 -m pip install 'geopandas>=1.0,<2'`.
Only coverage checks or the advanced repair methods require
`python3 -m pip install 'geopandas>=1.1,<2' 'shapely>=2.1'` if existing versions are too old.
For the CLI route: `sudo apt install gdal-bin` (Ubuntu/Debian). Keep an existing version
that supports the chosen recipe; do not upgrade it for unused features.

## Audit first

For CLI-only work, inspect with `ogrinfo` and follow the [GDAL checks](references/geometry-validity.md#gdal-command-line).
Use a route covering the requested checks; running both routes is unnecessary.

For Python, discover layers with `gpd.list_layers("input.gpkg")`, then inspect fields/CRS.
Replace `features` and `id` below with discovered names; retain source row positions if
no stable ID exists, without inventing business IDs.

```python
import geopandas as gpd

src = gpd.read_file("input.gpkg", layer="features")
comparable_geometry = ~src.geometry.isna() & ~src.geometry.is_empty
duplicate_geometry = (
    comparable_geometry
    & src.geometry.normalize().duplicated(keep=False)
)
report = {
    "features": len(src),
    "crs": str(src.crs),
    "bounds": src.total_bounds.tolist(),
    "geometry_types": src.geom_type.value_counts(dropna=False).to_dict(),
    "has_z": bool(src.geometry.has_z.any()),
    "null_geometry": int(src.geometry.isna().sum()),
    "empty_geometry": int(src.geometry.is_empty.sum()),
    "invalid_geometry": int((~src.geometry.is_valid & ~src.geometry.isna()).sum()),
    "duplicate_id": int(src["id"].duplicated(keep=False).sum()),
    "duplicate_geometry": int(duplicate_geometry.sum()),
}
print(report)
```

A missing CRS requires `crs-reprojection-france` before repair or measurement. Check its
area of use when available:

```python
outside_crs_area = None
if src.crs.area_of_use is not None:
    west, south, east, north = src.crs.area_of_use.bounds
    lon_min, lat_min, lon_max, lat_max = src.loc[comparable_geometry].to_crs(4326).total_bounds
    outside_crs_area = not (west <= lon_min <= lon_max <= east
                            and south <= lat_min <= lat_max <= north)
print("Outside the CRS area of use:", outside_crs_area)
```

`None` means unavailable (for example custom WKT): use the documented extent/control
points, never substitute EPSG:2154. Antimeridian areas need wrap-aware checks. An extent
outside the CRS area suggests a wrong CRS: use `crs-reprojection-france` before repair or
measurement. A control feature can also reveal swapped axes.

Keep nulls (no value) separate from empties (no coordinates). Inspect invalidity reasons
before repair; strip their coordinate suffix only when counting reasons:

```python
bad = ~src.geometry.isna() & ~src.geometry.is_valid
reasons = src.geometry[bad].is_valid_reason()
print(src.loc[bad, ["id"]].assign(reason=reasons))
print(reasons.str.replace(r"\[.*\]$", "", regex=True).value_counts())
```

## Check topology between features

`is_valid` checks each feature alone. Parcels, communes or land-cover polygons can all be
valid and still overlap, leave gaps or have shared edges that do not match. For a layer
meant to tile an area, after the per-feature repair:

```python
print(src.geometry.is_valid_coverage())  # GeoPandas >= 1.1; False: overlaps or unmatched edges
```

See [references/coverage-topology.md](references/coverage-topology.md) for overlap pairs,
gaps, the GDAL commands and the repair policy.

## Repair deliberately

```python
clean = src.copy()
quarantine_mask = clean.geometry.isna() | clean.geometry.is_empty
quarantine = clean.loc[quarantine_mask].copy()
clean = clean.loc[~quarantine_mask].copy()
bad = ~clean.geometry.is_valid
clean.loc[bad, "geometry"] = clean.geometry[bad].make_valid()
```

Review quarantine and geometry-type changes: `make_valid()` can return MultiPolygons,
lines or collections. Never silently discard parts. For polygon-only output, use
`make_valid(method="structure", keep_collapsed=False)` (GeoPandas ≥ 1.1): it returns
polygons only, and a fully collapsed polygon becomes `POLYGON EMPTY`, so quarantine empty
results again after the repair. See [repair strategies](references/geometry-validity.md).

When discarding lower-dimensional collection parts is acceptable:

```bash
ogr2ogr -f GPKG repaired.gpkg input.gpkg -makevalid
```

`ogr2ogr -makevalid` removes those parts; use Python or GDAL ≥ 3.12's
`gdal vector make-valid --keep-lower-dim` to retain them for review.
[Attribute checks](references/attributes-and-duplicates.md) cover schema, IDs and duplicates.

## Validate the output

Write to a **new** file, reopen it, and repeat the audit:

For the Python route:

```python
clean.to_file("repaired.gpkg", layer="features")
check = gpd.read_file("repaired.gpkg", layer="features")
assert len(check) == len(clean)
assert len(check) + len(quarantine) == len(src)
assert check.crs == clean.crs
assert not check.geometry.isna().any()
assert not check.geometry.is_empty.any()
assert check.geometry.is_valid.all()
assert check["id"].duplicated(keep=False).sum() == clean["id"].duplicated(keep=False).sum()
print(check.geom_type.value_counts())
print("Area before/after:", src.loc[clean.index].area.sum(), check.area.sum())
```

Also compare bounds, feature counts and key aggregates with the source. A successful write
is not proof of correctness: investigate unexpected feature loss, geometry-type changes or
large area differences. Measure areas in a projected CRS, and remember that an invalid
polygon has no reliable area (a bowtie reports 0). Require `id.is_unique` only when the
dataset contract says IDs must be unique; shared identifiers can be legitimate for
multipart or temporal records.

## Report the result

Report input source/layer and edition/access date when known, output paths/format, CRS,
extent, features read/written/quarantined, issues by class and severity, repairs applied,
geometry-type/area changes and unresolved choices. Separate failed checks, warnings and
checks not performed; keep unknown metadata explicit.

## References

- [references/geometry-validity.md](references/geometry-validity.md) — null/empty/invalid
  geometry, validity reasons, `make_valid` methods, suspicious valid geometries, precision
  and CLI audit and repair.
- [references/coverage-topology.md](references/coverage-topology.md) — gaps, overlaps and
  unmatched shared edges between polygons, with GeoPandas and GDAL.
- [references/attributes-and-duplicates.md](references/attributes-and-duplicates.md) — IDs,
  required fields, domains, exact and geometry duplicates, schema and audit reports with
  severity levels.

## Additional resources

- GeoPandas validity methods: <https://geopandas.org/en/stable/docs/user_guide/geometric_manipulations.html>
- Shapely `make_valid`: <https://shapely.readthedocs.io/en/stable/reference/shapely.make_valid.html>
- GDAL `ogr2ogr`: <https://gdal.org/programs/ogr2ogr.html>
- GDAL `gdal vector check-geometry`: <https://gdal.org/en/stable/programs/gdal_vector_check_geometry.html>
