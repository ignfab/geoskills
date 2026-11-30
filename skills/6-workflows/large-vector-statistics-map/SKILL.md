---
name: large-vector-statistics-map
description: Diagnose a large vector dataset, compute reliable statistics and prepare a lightweight map with Mapshaper simplification when vertices are the bottleneck. Use when the user wants a workflow combining too many vector features or vertices, statistical analysis and visualization. For simplification alone use mapshaper-simplify; for one-table summaries alone use geospatial-descriptive-statistics; for rendering existing results alone use map-illustration.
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

1. Identify the statistical question, study population/AOI, required fields and units,
   output map size/zoom, and any size or accuracy target. Inspect metadata first with
   `geodata-intake` or `ogrinfo -so -al input.gpkg`. Discover layer names, CRS, field types,
   counts and bounds before loading geometry. Count/estimate vertices on a bounded preview
   when a full read would exceed memory; label estimates and do not extrapolate statistics.
2. Distinguish the bottlenecks, which can coexist:
   - **Many features:** filter at the source to the requested population using
     `gdal-vector-processing` or `geopf-wfs-download`. If the question needs counts/sums
     per zone, use `spatial-aggregation` on reference geometry, retaining empty zones and
     reporting unmatched/multiple assignments. Do not drop random objects to make a map fit.
   - **Many vertices:** simplify neighboring polygons together with `mapshaper-simplify`
     after establishing the statistical population. Points do not benefit from boundary
     simplification. Do not split neighboring polygons into independently simplified tiles.
   - **Many properties:** retain only IDs and fields required for statistics, joins and
     display; do not discard the source or needed denominators.
3. Reduce reads before materializing a huge GeoJSON: select fields, spatial/attribute
   filters or aggregates at the source. A bounding box is a candidate filter, not an exact
   AOI selection. Clipping changes geometries and area denominators: choose whole-object
   selection versus clipping deliberately. Mapshaper is memory-bound; it is not a streaming
   solution for an arbitrarily large input. If a bounded read still cannot fit, report that
   limit and use source-side aggregation rather than retrying the entire file.

## Compute, simplify and render

1. Audit the chosen reference subset with `vector-data-quality`. Select unique, non-null
   string IDs; preserve leading zeros. Record filters, source edition and missing values.
   Keep source, analysis and display CRSs explicit; resolve missing source CRS from metadata.
2. Compute attribute summaries with `geospatial-descriptive-statistics`, or object-to-zone
   indicators with `spatial-aggregation`, **before display generalization**. Compute areas,
   lengths, distances, densities and spatial assignments using reference geometry in a
   suitable measurement CRS and units. Keep an already suitable/requested CRS; Lambert-93
   is only a fallback for suitable mainland-France data, never an inferred source CRS.
3. Create an ID-only display input from reference zones/features. For a first polygon
   preview, retain 20% of removable vertices (an example, not a target or error bound):

```bash
mapshaper display-input.geojson \
  -simplify 20% weighted keep-shapes \
  -proj wgs84 -o format=geojson display-simplified.geojson
```

   Run in the foreground, at unused paths. Compare variants from the same original at
   the intended map scale. `keep-shapes` does not preserve every island or hole. Keep
   shared topology and validate displacement/area changes; do not add automatic cleaning.
4. Join the statistical table to the display geometry by ID with a one-to-one check, never
   by row position. Reopen exports and require unchanged ID sets and indicator values.
   Attribute-only summaries may follow simplification only if rows and attributes are
   verified unchanged. If geometry-based analysis on simplified shapes is explicitly
   requested, label it approximate and compare the requested indicators against reference
   results on a justified control set, including borders and small parts; visual similarity
   alone is not an accuracy test. Without that comparison, do not claim equivalence.
5. Render a PNG by default with `map-illustration` or the local recipe. A preliminary
   preview may precede statistics; the final map uses the validated indicators. For
   requested HTML, keep the payload bounded and verify it in a browser. If feature count
   remains too large, use appropriate statistical zones or a static image; further vertex
   reduction cannot remove the per-feature browser overhead.

## Validate the output

Reopen the statistical CSV, display file and map. Check nonzero expected row/feature
counts, IDs and one-to-one joins, null rules and reconciled totals for the chosen
population. An empty subset is a no-data result, not a substantive statistical result.
Verify the expected CRS, plausible extent and units, and independently check representative
indicator magnitudes. Check valid/nonempty display polygons, shared borders, lost parts
and holes, per-unit area change and boundary displacement in the analysis CRS.

Report features, vertices and bytes separately before/after, filters/aggregation,
simplification parameters and reference versus display measurements. Recomputed display
areas must never replace the reference denominator. Inspect the actual map visually at
its intended size, including small parts, title, legend, missing values and source note.
For HTML test zoom, pan, visibility and tooltips, and record external resources. Record
versions, source date, output paths and unchanged sources; distinguish failed and
unperformed checks. Do not claim a speed improvement or a large-data benchmark without
measurement. Missing Mapshaper means the simplification stage remains unperformed.

## References

- [Local recipe and stage handoffs](references/local-recipe.md): bounded polygon example,
  reference measurements, verified ID joins and a static map.
- [Official Mapshaper simplification guide](https://mapshaper.org/docs/guides/simplification.html):
  retained vertices and shape-retention limits.
