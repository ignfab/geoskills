# large-vector-statistics-map

**Family:** [6. Solve a business need](../README.md).

Turn a large vector dataset into reliable statistics and a lightweight map. The workflow
diagnoses whether features, vertices or attributes dominate, computes indicators on the
reference population, then joins them to a separate display layer. Mapshaper is used when
polygon complexity warrants simplification; it does not reduce the number of objects.

## When to use it

- Prepare statistics and a map from a polygon dataset that is too detailed to display.
- Decide between source filtering, territorial aggregation and vertex simplification.
- Preserve area/density indicators while reducing display vertices and file size.
- Handle many points by aggregation when polygon simplification cannot help.

## When to use another skill

- Simplification alone: [`mapshaper-simplify`](../../3-prepare/mapshaper-simplify/README.md).
- Attribute summaries alone: [`geospatial-descriptive-statistics`](../../4-analyze/geospatial-descriptive-statistics/README.md).
- Rendering an existing result alone: [`map-illustration`](../../5-publish/map-illustration/README.md).

## What you get

- A statistical table and a separate display layer joined by unique string IDs, with
  reference areas/denominators preserved; a PNG by default, or requested HTML.
- A report separating feature counts, vertex counts and measured file bytes; source
  filters, aggregation choices, CRS/units, simplification settings and source edition.
- Reopened exports, checked ID sets/indicator values, reconciled totals, plausible
  magnitudes and bounds, valid geometry, shared borders and part/hole/displacement checks.
- Visual inspection of the actual map, including small features and legend readability;
  browser checks and external-resource disclosure for HTML. Failed and unperformed
  checks are explicit. Source data stay unchanged.

Geometry-based statistics use reference geometry. If the user explicitly requests
approximate analysis on simplified geometry, the workflow compares the requested
indicators with reference results before claiming equivalence. It makes no unmeasured
performance claim: the local recipe requires a bounded subset that fits memory.

## Requirements

Use existing compatible tools and only the selected stages:

- Local vector analysis/checks: GeoPandas ≥ 1.0, Shapely ≥ 2, Pandas and pyproj. Check with
  `python3 -c "import geopandas, pandas, shapely, pyproj; print(geopandas.__version__, shapely.__version__)"`.
  User-run installation: `python3 -m pip install 'geopandas>=1.0,<2' 'shapely>=2,<3'`.
- Only for polygon simplification: Mapshaper 0.7.83 with Node.js ≥ 20.11; check
  `node --version` and `mapshaper -version`. User-run command:
  `npm install --global mapshaper@0.7.83`.
- Only for the static recipe: Matplotlib ≥ 3.7; check
  `python3 -c "import matplotlib; print(matplotlib.__version__)"`. User-run command:
  `python3 -m pip install 'matplotlib>=3.7,<4'`.
- Only for bounded extraction with GDAL: `ogrinfo --version`, `ogr2ogr --version`;
  user-run Debian/Ubuntu command: `sudo apt install gdal-bin`.

No network service, API key or QGIS is required for local inputs. Requested HTML uses
the dependencies of `map-illustration`. Agents never install software or run interactive
setup. Missing Mapshaper leaves simplification outstanding; missing rendering tools
leave the map outstanding without blocking the statistics.

## MCP servers

Optional. A connected PostGIS MCP server is used first when it already holds the inputs:
the agent reads its tool list and metadata, then computes filtered counts and aggregates
with read-only queries. It never asks for credentials. Without the server, or when a call
fails, supplied files or a user-provided export support the local route. Simplification,
file joins and rendering remain local stages; see [MCP servers](../../../docs/mcp-servers.md).

## Installation

```bash
npx skills add ignfab/geoskills --skill large-vector-statistics-map
```

The whole family installs with `npx skills add https://github.com/ignfab/geoskills/tree/main/skills/6-workflows`.

## Example

> This polygon layer is too detailed for a map. Compute population density using its
> original areas, simplify a display copy with Mapshaper, then deliver the statistical
> table and a PNG. Preserve the unit identifiers and explain the measured reduction.

After computing statistics, create an ID-only display input, then run:

```bash
mapshaper display-input.geojson \
  -simplify 20% weighted keep-shapes \
  -proj wgs84 -o format=geojson display-simplified.geojson
```

The [local recipe](references/local-recipe.md) demonstrates reference areas/densities,
a checked one-to-one join and static rendering. The complete sequence is inspection →
population selection or aggregation → reference statistics → display simplification →
ID join → map and validation. A preliminary visual preview can come earlier.

## Contents

| File | Purpose |
| --- | --- |
| [SKILL.md](SKILL.md) | Volume diagnosis, statistical/display separation, stage selection and validation. |
| [references/local-recipe.md](references/local-recipe.md) | Bounded polygon example with reference statistics, ID join and static rendering. |

## Tests

[Scenarios](../../../tests/large-vector-statistics-map.md): 3 positive + 3 negative
French prompts. [Offline recipe tests](../../../tests/test_large_vector_statistics_map.py)
check reference measures, reordered and missing IDs, and map output; the optional
Mapshaper integration checks simplification without changing indicators.
These small synthetic fixtures check correctness, not large-data performance. No live test.

## Related skills

- [`geodata-intake`](../../3-prepare/geodata-intake/README.md) and
  [`vector-data-quality`](../../3-prepare/vector-data-quality/README.md) inspect inputs.
- [`gdal-vector-processing`](../../3-prepare/gdal-vector-processing/README.md) and
  [`geopf-wfs-download`](../../2-access/geopf-wfs-download/README.md) bound extraction.
- [`spatial-aggregation`](../../4-analyze/spatial-aggregation/README.md) reduces objects
  into territorial indicators; [`geospatial-descriptive-statistics`](../../4-analyze/geospatial-descriptive-statistics/README.md)
  describes one table.
- [`mapshaper-simplify`](../../3-prepare/mapshaper-simplify/README.md) handles shared
  topology and simplification choices; [`map-illustration`](../../5-publish/map-illustration/README.md)
  handles static and interactive delivery.
