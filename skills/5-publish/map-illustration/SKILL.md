---
name: map-illustration
description: Create lightweight cartographic illustrations from existing geodata, with a static PNG by default, optional SVG/PDF, and optional interactive HTML. Use when the user wants a map image for a report or slide, an export of an existing QGIS map, or a small interactive map with or without QGIS. Use qgis-layer-styling for QML alone, qgis-project-builder for QGZ/QGS assembly alone, and mapshaper-simplify for geometry simplification alone. Not for data analysis, atlases, or hosting a website.
license: MIT
---

# Map illustration

Make a readable map of an **existing result**. Default to a static PNG; produce interactive
HTML only when requested or useful for inspecting features. Select a renderer from the
available environment and source material, not from a requirement to use QGIS everywhere.

## MCP servers

Optional. A QGIS MCP server drives the QGIS session the user has open. Its tools mention
QGIS (for example `get_layers`, `zoom_to_layer`, `render_map`), and their names differ
between servers, so read the tool list. When one is connected and the request is an image
of **the map the user has open**, use its map rendering tool first, after reading its
input schema for the output path and size, with an output path you checked is unused: it
does not save the project. Then apply *Validate the output* to that file and compare it
with the layer list: some servers draw hidden layers, ignore the layer order or do not
reproject. Say that the image is the server's rendering of the current extent, without an
added title or legend, and mention any hidden layer the list shows. Do not change the
user's layers, styles or extent unless asked. If the rendering tool fails, ask the user
for the saved project file or the data; never save their project yourself.

For data files and HTML maps, choose a route below. Without a QGIS MCP server, or when a
call fails, choose a route below as well and say so. Never install, configure or start an
MCP server or a QGIS plugin yourself.

## Prerequisites

Check only the chosen route; never install software or run interactive setup/login.
If dependencies are absent, give the corresponding command for the user to run:

| Route | Check | User-run installation example |
| --- | --- | --- |
| Static without QGIS | `python3 -c "import geopandas, matplotlib, PIL"` | `python3 -m pip install 'geopandas>=1.0,<2' 'matplotlib>=3.7,<4'` |
| Interactive without QGIS | `python3 -c "import geopandas, folium"` | `python3 -m pip install 'geopandas>=1.0,<2' 'folium>=0.16,<1'` |
| Existing QGIS map | `python3 -c "from qgis.core import Qgis; print(Qgis.QGIS_VERSION)"` | `sudo apt install qgis python3-qgis` on configured Debian/Ubuntu repositories |
| Raster without QGIS | `python3 -c "import rasterio, matplotlib"` | `python3 -m pip install 'rasterio>=1.3' 'matplotlib>=3.7,<4'` |

Helpers use GeoPandas ≥ 1.0, Matplotlib ≥ 3.7, Folium ≥ 0.16, or QGIS 3.34–3.x as relevant.
Numeric colours in HTML also use Matplotlib (if missing, user-run
`python3 -m pip install 'matplotlib>=3.7,<4'`); a uniform HTML map does not need it.
Static images do not need Folium. Add only missing packages, not all rendering routes.
QGIS runs use its own Python environment and `QT_QPA_PLATFORM=offscreen` when headless.

## Choose and render

1. Inspect actual layers, fields, CRS, extent, geometry, missing values and source/edition.
   Identify audience, main message, final display size and requested interaction. Prefer
   local data and no basemap when it adds no useful context. Do not compute new indicators
   to fill a map legend; use `spatial-aggregation` or `geospatial-descriptive-statistics` first.
2. Choose the [rendering route and size budget](references/design-and-size.md). Use
   GeoPandas/Matplotlib for simple static maps; reuse QGIS for existing project styles,
   labels or mixed raster/vector composition. Use Folium for a modest vector HTML map.
   Browser access to JavaScript/CSS or tiles is a separate dependency from file generation.
   Preserve a suitable source/project or requested display CRS. Lambert-93 is only a
   fallback for a suitable metropolitan-France map. The helper accepts geographic and
   projected CRSs, including feet/custom definitions. It converts projected units for a
   metre scale bar, drawn only where the scale factor stays within 1 % of 1 over the map
   (never in EPSG:3857 in metropolitan France); geographic maps get no bar and draw a
   degree of longitude cos(mid-latitude) times as long as a degree of latitude.
3. For a simple vector image, inspect/select a layer, then run this helper relative to
   the installed skill directory. Set `DISPLAY_CRS` to the chosen definition, or omit
   `--crs` to keep the input CRS. Replace sample names with the inspected values:

```bash
python3 scripts/render_vector.py input.gpkg output/illustration --layer zones \
  --crs "$DISPLAY_CRS" --title 'Study area' --source-note 'Source: supplied data; edition unknown'
```

Add `--column indicator --units 'documented unit'` for a continuous numeric colour scale.
Use `--formats png svg` for a small vector companion, or `--formats png html --tooltip id`
for both outputs. The helper requires a new directory, keeps nulls separate from zero and
exports only explicitly selected tooltip fields. Read [Python rendering](references/python-rendering.md)
for multiple layers, rasters and the limits of this intentionally small helper.
4. For an existing project, follow [QGIS export](references/qgis-export.md): export its
   visible layer order without saving changes to it. An image render is not a reusable QML
   or a newly assembled QGZ. Use `qgis-layer-styling` or `qgis-project-builder` for those outputs.
5. For HTML, follow [interactive delivery](references/interactive-html.md), including
   resource dependencies, tooltip selection and actual browser checks. No web framework,
   server, hosting or full QGIS project is needed for a small local HTML delivery.
   `--crs` selects the static display only; the Leaflet recipe uses longitude/latitude
   GeoJSON and Web Mercator display, recorded separately in the report.

## Validate the output

Reopen the actual PNG/SVG/PDF or HTML, not just its source data. Check nonempty content,
pixel/page dimensions, extent and expected features; verify display CRS and plausible
placement against the input. Inspect the image visually at its intended size: no clipped
title/legend, unreadable text, hidden features or nodata painted as a real value. A file
signature or nonwhite-pixel count alone is insufficient. Inspect PDF/SVG via a rendered
preview when needed; keep text/legend readable after size optimization.

For HTML, open the delivered file in a browser, test zoom, pan, layer visibility and a
tooltip, and check resource errors. Test without network before claiming offline support.
If a browser/render preview is unavailable, report that check as unperformed. Check all
exported properties, source hashes and file bytes. Preserve attribution; report renderer
version, input/source date, fields/units, CRS, dimensions, simplification/downsampling,
actual size, external dependencies and checks performed. An empty input needs an explicit
no-data illustration or explanation, not a plausible-looking empty basemap.

## References

- [Design and size](references/design-and-size.md): route selection and restrained map design.
- [Python rendering](references/python-rendering.md): static vectors, overlays and bounded raster previews.
- [QGIS export](references/qgis-export.md): existing project PNG and layout export.
- [Interactive delivery](references/interactive-html.md): lean Folium, browser QA and offline limits.
