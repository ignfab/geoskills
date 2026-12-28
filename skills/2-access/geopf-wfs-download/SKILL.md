---
name: geopf-wfs-download
description: Downloads WFS data from the French Géoplateforme (data.geopf.fr) to various formats using ogr2ogr, and checks whether a WFS export is complete. Use when the user wants to download or export GPF/IGN WFS layers (BD TOPO, ADMIN EXPRESS, cadastre) to GeoJSON, GeoPackage, Shapefile, GeoParquet, GML or another vector format from https://data.geopf.fr/wfs/ows, or asks whether a WFS export or download is complete or missing features (feature count against the matched count, duplicate or missing source IDs, failed pages).
license: MIT
---

# Géoplateforme WFS download (ogr2ogr)

Download WFS layers from the French Géoplateforme (data.geopf.fr) and convert them to
vector formats using **ogr2ogr**.

To process the downloaded layers in Python (joins, buffers, overlays), see the
`geopandas-vector-analysis` skill. The WFS serves vector features only: for orthophotos and other map
images, use `geopf-raster-download`.

## MCP servers

Optional. Use a connected [Geocontext](https://github.com/ignfab/geocontext) MCP server
first for discovery and counts; downloads and conversions still use `ogr2ogr`.
Read the connected tool list and schemas: Geocontext 0.9 uses `gpf_wfs_*` names and
`result_type: "hits"`; later versions use the names below.

- Find layers/fields with `gpf_search_types` and `gpf_describe_type`. Their bundled
  catalogue is not live metadata: confirm names with `ogrinfo -so` before filters or
  field selection. Missing search results require a GetCapabilities check.
- For a named municipality, use `geocode` then `adminexpress`. Check `fulltext`, `kind`,
  `city`, `zipcode` and the returned unit; disambiguate with the postcode, not the
  department name. The returned `feature_ref` can filter a count.
- Use `gpf_count_features` with the download's filter for the order of magnitude. A box
  count compares envelopes, like a WFS `BBOX`, and can exceed a correct `-spat` export at
  the edge; for completeness, count the box with `INTERSECTS`
  ([references/completeness.md](references/completeness.md#count-a-box-export)).
  Municipality intersection and bounding-box selection are different filters.
- For answers without files, use `gpf_count_features` or `gpf_get_features` (attributes,
  100 by default, 5,000 maximum); compare `numberReturned` with `numberMatched`.

Capped server output cannot replace file exports, even when a tool returns geometry.
Without Geocontext, or when a call fails, use the commands below.
Never install, configure or start an MCP server yourself.

## Prerequisites

- Working **GDAL** CLI tools (`ogr2ogr` and `ogrinfo`) from the same environment, with
  WFS read support and an output driver that can create the requested vector format.
- `curl` for discovery/count requests; Python 3 for the optional GeoPackage completeness
  helper (standard library only). If missing, user-run commands are `sudo apt install curl`
  and, only for the helper, `sudo apt install python3`.
- Check capabilities before downloading. For GeoParquet, use the following commands;
  replace `Parquet` with the requested driver for other formats (e.g. `GPKG`, `GeoJSON`):

```bash
ogr2ogr --version
ogrinfo --format WFS
ogrinfo --format Parquet
```

The output driver must report vector support and `Create()` capability, not merely
appear in the driver list. A GDAL version number alone does not prove driver availability.

Install: `sudo apt install gdal-bin` (Ubuntu/Debian) or
`conda install -c conda-forge libgdal-core` for native CLI tools.
For a requested GeoParquet export with a missing driver, offer only the corresponding
plugin: `conda install -c conda-forge libgdal-arrow-parquet` in the compatible environment.
Reuse an existing capable GDAL before proposing a
[full container](references/formats.md#missing-gdal-or-parquet-support).

## Tooling rule

Use `ogr2ogr` for downloads/conversions; never silently substitute Python, `uv` or another
format. If GDAL, WFS or the requested writable driver is unavailable, explain the missing
capability and offer an existing capable environment, installation or container. Ask which
route only if the user has not chosen; recheck capabilities there.

Never install software, pull packages/images or run interactive setup yourself; provide
commands for the user. Existing Python packages are a last resort when no GDAL route is
usable, after explaining the tradeoff and obtaining agreement. An explicit request for
Python takes precedence.

## WFS endpoint

`https://data.geopf.fr/wfs/ows` (WFS 2.0). Layer names include a namespace prefix;
discover them through [MCP servers](#mcp-servers) or GetCapabilities below.

## Discover before querying

Do not guess layer or field names: they change between editions (`ADMINEXPRESS-COG.2025`
became `ADMINEXPRESS-COG.LATEST`), and a wrong field name in `-where` fails or returns
nothing. Read them from the service first:

```bash
# Layer names matching a theme (a few seconds; listing every layer with ogrinfo takes minutes)
curl -fsS "https://data.geopf.fr/wfs/ows?SERVICE=WFS&VERSION=2.0.0&REQUEST=GetCapabilities" \
  | grep -o "<Name>[^<]*ADMINEXPRESS-COG.LATEST[^<]*</Name>"
# Fields, geometry type and CRS of one layer
ogrinfo -so -nocount -noextent "WFS:https://data.geopf.fr/wfs/ows" "ADMINEXPRESS-COG.LATEST:commune"
```

For a named area (commune, department), take its boundary from ADMIN EXPRESS instead of
typing a bounding box from memory: see *Selecting features inside a named area* in
[references/ogr2ogr-options.md](references/ogr2ogr-options.md).

## Basic syntax

```bash
ogr2ogr -f <FORMAT> <output_file> "WFS:https://data.geopf.fr/wfs/ows" <typename>
```

Download a small Toulouse extract to GeoPackage, the recommended default format:

```bash
ogr2ogr -spat 1.43 43.59 1.45 43.61 -spat_srs EPSG:4326 -f GPKG batiments.gpkg \
  "WFS:https://data.geopf.fr/wfs/ows" \
  "BDTOPO_V3:batiment"
```

**Bound nationwide layers** such as `BDTOPO_V3:batiment` to the requested area. A full
download is several gigabytes. Add `-limit` only for a sample; it can truncate an extract
and must not be presented as a complete dataset:

```bash
ogr2ogr -f GeoJSON -lco RFC7946=YES -limit 5000 \
  -spat 1.43 43.59 1.45 43.61 -spat_srs EPSG:4326 \
  batiments_extract.geojson \
  "WFS:https://data.geopf.fr/wfs/ows" \
  "BDTOPO_V3:batiment"
```

## Validate the output

Before reporting a download as complete:

- Reopen the output with the same capable GDAL environment/container used to create it;
  the host's `ogrinfo` may lack the driver even when the container has it.
- Run `ogrinfo -so <output> <layer>`: the feature count must be non-zero, the CRS the one
  expected, and the extent must cover the requested area.
- Compare with an order of magnitude you know. For polygons, compute the total area in
  a suitable projected CRS with verified linear units, converting area to the reported
  units. Lambert-93 is a fallback for suitable metropolitan-France data only (see
  *Selecting features inside a named area* in the options reference).
- For an export expected to be complete, the count must equal a hits count of the same
  filter: for a `-spat` box, `INTERSECTS` on that box, not `BBOX`, which compares
  envelopes and can count a few more objects (see
  [references/completeness.md](references/completeness.md#count-a-box-export)).
- Say explicitly when the result is a sample (`-limit`) or when pages failed.
- Run long downloads in the foreground, with `-progress`. Do not pipe `ogr2ogr` through
  `head` or `tail`, which hides progress and can cut the output.

## Report the result

Report source/edition/date (or unknown), output path/format, CRS/units, extent/counts
(or raster dimensions), method and checks. Separate failures, warnings and unperformed
checks. Advice-only requests need evidence, not invented files.

## References

- [references/completeness.md](references/completeness.md) — verify export counts (with
  `INTERSECTS` for a box) and source IDs; handle incomplete or interrupted jobs.
- [references/formats.md](references/formats.md) — output formats, `-f` driver names and
  examples, including missing-driver options and one-file-per-layer GeoParquet exports.
- [references/ogr2ogr-options.md](references/ogr2ogr-options.md) — filtering, reprojection,
  field selection, performance and troubleshooting.

## Additional resources

- GDAL WFS driver: <https://gdal.org/drivers/vector/wfs.html>
- ogr2ogr: <https://gdal.org/programs/ogr2ogr.html>
- Géoplateforme diffusion: <https://cartes.gouv.fr/aide/fr/guides-utilisateur/utiliser-les-services-de-la-geoplateforme/diffusion/>
