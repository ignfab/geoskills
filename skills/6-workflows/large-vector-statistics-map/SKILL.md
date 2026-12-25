---
name: large-vector-statistics-map
description: Diagnose a large vector dataset, compute reliable statistics and prepare a lightweight map with Mapshaper simplification when vertices are the bottleneck. Use when the user wants a workflow combining too many vector features or vertices, statistical analysis and visualization. For simplification alone use mapshaper-simplify; for one-table summaries alone use geospatial-descriptive-statistics; for rendering existing results alone use map-illustration.
license: MIT
---

# From a large vector to statistics and a lightweight map

Deliver a statistical table, a separate display layer, a map and a short before/after
report. Own the population, identifiers and measurement rules across stages. Simplifying
boundaries removes **vertices**, not features: it cannot by itself solve too many objects.
Keep the reference data unchanged. Specialized skills are optional helpers; the
[local recipe](references/local-recipe.md) also works when this skill is installed alone.

## MCP servers

Optional. When the inputs already live in a PostGIS database and a PostGIS MCP server is
connected, use it first for metadata, filtered counts and aggregates. Read its tool list
and input schemas: SQL tool names differ between servers. Discover tables, columns,
geometry types and SRIDs before querying. Bound exploratory row queries with `LIMIT`;
compute totals over the full selected population, not the limited preview. Run read-only
queries: `SELECT` without `INTO`, and no function that changes data, schema or SRID.
Export only the required result and display geometries for the file stages below.
Without such a server, or when a call fails, use supplied files or ask for an export;
never ask for database credentials. Never install, configure or start an MCP server yourself.

## Prerequisites

Reuse a compatible existing environment. Check only the stages selected below. Never
install software yourself, including with auto-installing `npx`, or run interactive setup.
Give only missing packages to the user to install.

| Stage | Check | User-run installation example |
| --- | --- | --- |
| Local vector statistics and validation | `python3 -c "import geopandas, pandas, shapely, pyproj; print(geopandas.__version__, shapely.__version__)"` | `python3 -m pip install 'geopandas>=1.0,<2' 'shapely>=2,<3'` |
| Polygon simplification, only if needed | `node --version` and `mapshaper -version` | With Node.js ≥ 20.11: `npm install --global mapshaper@0.7.83` |
| Static map without an existing renderer | `python3 -c "import matplotlib; print(matplotlib.__version__)"` | `python3 -m pip install 'matplotlib>=3.7,<4'` |
| Bounded extraction before loading a large local file | `ogrinfo --version` and `ogr2ogr --version` | `sudo apt install gdal-bin` on Debian/Ubuntu |

GeoPandas ≥ 1.0 and Shapely ≥ 2 are used by the local recipe; its Matplotlib stage is
separate. No service, API key, QGIS or HTML library is required. For requested HTML use
`map-illustration` and check that route's dependencies only. A missing renderer does not
prevent statistics; report an outstanding map rather than claim full delivery.

## Diagnose and choose the reduction

Identify the question, population/AOI, fields/units and map size/zoom/accuracy targets.
Inspect layers, CRS, field types, counts and bounds before loading geometry, with
`geodata-intake` or `ogrinfo -so -al input.gpkg`. If needed, estimate vertices from a
bounded preview; label estimates, never extrapolate statistics.

- **Features:** filter the requested population at source with `gdal-vector-processing`
  or `geopf-wfs-download`; for zone indicators use `spatial-aggregation` on reference
  geometry, retaining empty zones and auditing unmatched/multiple assignments. Never
  drop random objects. Boundary simplification cannot reduce a point population.
- **Vertices:** simplify neighboring polygons together with `mapshaper-simplify`;
  independently simplified tiles can break shared borders.
- **Properties:** retain only IDs, measures and required denominators/tooltip fields;
  keep the source unchanged.

Bound reads/exports before creating GeoJSON. A bounding box supplies candidates, not an
exact AOI. Choose whole-object selection versus clipping explicitly: clipping changes
areas/denominators. Mapshaper needs the input in memory; if the subset still cannot fit,
use source-side aggregation and report the limit instead of retrying a full read.

## Compute, simplify and render

1. Audit reference data with `vector-data-quality`; record source/edition, filters and
   missingness, and select unique non-null string IDs, keeping leading zeros. Resolve
   source CRS from metadata and distinguish analysis/display CRSs. Preserve a suitable
   existing or requested CRS; Lambert-93 is only a fallback for suitable mainland-France
   data, never an inferred source CRS.
2. Compute attribute summaries with `geospatial-descriptive-statistics` or zone indicators
   with `spatial-aggregation` **before display generalization**. Areas, lengths, distances,
   density denominators and spatial assignments use reference geometry and suitable
   measurement units.
3. Export ID-only display polygons. Example preview retaining 20% of removable vertices,
   not a file-size target or error bound:

```bash
mapshaper display-input.geojson \
  -simplify 20% weighted keep-shapes \
  -proj wgs84 -o format=geojson display-simplified.geojson
```

   Use unused paths and foreground commands. Compare variants from the original at the
   intended scale; `keep-shapes` does not preserve every island/hole. Check shared borders,
   displacement and area changes without automatic cleaning.
4. Join by ID, never position; validate one-to-one matching and unchanged IDs/indicators
   after export. Attribute-only statistics may follow simplification if rows/values remain
   unchanged. Explicitly requested geometry analysis on simplified shapes is approximate:
   compare indicators with reference results on a justified control set including borders
   and small parts. Visual similarity alone cannot establish equivalence.
5. Render PNG by default with `map-illustration` or the local recipe; preliminary previews
   may precede statistics. Requested HTML needs a bounded payload and browser checks.
   If features remain too numerous, use statistical zones or a static image: vertex
   reduction cannot remove per-feature browser overhead.

## Validate the output

Reopen CSV, display layer and map. Reconcile population counts/nulls, unique IDs and
unchanged joined indicators; an empty subset is no data. Verify CRS, extent, units and
representative magnitudes. Check nonempty valid polygons, shared borders, part/hole loss,
per-unit area change and boundary displacement in the analysis CRS.

Report features, vertices and bytes separately, before and after; source/edition,
versions, filters, aggregation/simplification and output paths. Display areas never
replace reference denominators. Inspect the map at delivery size (small parts,
title/legend, nodata, source); for HTML test zoom, pan, visibility/tooltips and disclose
external resources. Verify unchanged sources; separate failed/unperformed checks. Missing
Mapshaper leaves simplification unperformed. Claim speed/scale improvements only with
measurements.

## References

- [Local recipe and stage handoffs](references/local-recipe.md): bounded polygon example,
  reference measurements, verified ID joins and a static map.
- [Official Mapshaper simplification guide](https://mapshaper.org/docs/guides/simplification.html):
  retained vertices and shape-retention limits.
