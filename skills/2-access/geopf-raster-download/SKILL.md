---
name: geopf-raster-download
description: Downloads raster data (orthophotos, Plan IGN, elevation) from the French Géoplateforme (data.geopf.fr) WMTS and WMS-R services to GeoTIFF or another raster format using GDAL, and lists the raster layers these services advertise. Use when the user wants to download or export GPF/IGN raster layers, orthophotos, tiles, Plan IGN maps or elevation data (DEM) from https://data.geopf.fr/wmts or https://data.geopf.fr/wms-r/wms, or asks which orthophoto, map or elevation layers are available in the Géoplateforme WMTS or WMS (GetCapabilities). To compare services rather than list layers, use geopf-service-selection.
license: MIT
---

# Géoplateforme raster download (WMS / WMTS)

Download raster layers — orthophotos, Plan IGN, elevation — from the French Géoplateforme
(data.geopf.fr) and convert them to GeoTIFF (or another raster format) with **GDAL**.

For **vector** layers (BD TOPO, ADMIN EXPRESS, cadastre…), use the `geopf-wfs-download`
skill instead. To process a downloaded raster (clip, mosaic, resample, COG) see
`gdal-raster-processing`; for coordinate-system choices see `crs-reprojection-france`.

## Prerequisites

- **GDAL** with the WMTS and WMS drivers (`gdalinfo`, `gdal_translate`, `gdalwarp`).
- Check driver support: `gdalinfo --formats | grep -iE "WMTS|WMS"`.

Install: `sudo apt install gdal-bin` (Ubuntu/Debian) or
`conda install -c conda-forge libgdal-core` for native CLI tools. Python bindings and QGIS
are not required for these extraction commands.
If a tool is missing, give the user the install command and let them run it; do not
install software yourself.

## Endpoints

Use the requested output CRS when suitable and supported; otherwise preserve an appropriate
source grid. Discover service CRSs/axis order, and transform the AOI accordingly. EPSG:2154
below is a metropolitan-France example, not a required target. Pixel sizes use target CRS
units; numeric elevations have their own vertical units/datum.

- **WMTS** (pre-rendered tile pyramid, cached, fastest): `https://data.geopf.fr/wmts`.
  GDAL needs the full GetCapabilities URL: `WMTS:https://data.geopf.fr/wmts` alone fails
  with HTTP 400.
- **WMS-R** (raster WMS, arbitrary CRS / extent / size): `https://data.geopf.fr/wms-r/wms`
- Capabilities:
  - `https://data.geopf.fr/wmts?SERVICE=WMTS&VERSION=1.0.0&REQUEST=GetCapabilities`
  - `https://data.geopf.fr/wms-r/wms?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetCapabilities`

**WMTS or WMS?** Prefer **WMTS** for pyramided layers (ortho, Plan IGN) in Web Mercator
(EPSG:3857) — it is tiled and cached. Use **WMS-R** when you need a specific source CRS
(e.g. Lambert-93 EPSG:2154), an exact pixel size, a server-side GeoTIFF, or elevation
values (32-bit float GeoTIFF).

## Basic syntax

List the available layers (each shown as a GDAL subdataset):

```bash
gdalinfo "WMTS:https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetCapabilities"
```

**Always restrict the extent** — a full-resolution nationwide raster is terabytes. Bounded
orthophoto extract via WMTS, reprojected to Lambert-93 (EPSG:2154) at 0.5 m, as GeoTIFF:

```bash
gdalwarp \
  -te 1.43 43.59 1.45 43.61 -te_srs EPSG:4326 \
  -t_srs EPSG:2154 -tr 0.5 0.5 \
  -of GTiff -co COMPRESS=DEFLATE \
  "WMTS:https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetCapabilities,layer=ORTHOIMAGERY.ORTHOPHOTOS" \
  ortho_toulouse.tif
```

For a specific source CRS, an exact size, or elevation values as a GeoTIFF, use **WMS-R**
(see [references/wms.md](references/wms.md)).

## Common layers

| Layer identifier | Content | Typical format |
|------------------|---------|----------------|
| `ORTHOIMAGERY.ORTHOPHOTOS` | Aerial orthophotos | JPEG (WMTS) / GeoTIFF (WMS) |
| `GEOGRAPHICALGRIDSYSTEMS.PLANIGNV2` | Plan IGN (base map) | PNG |
| `ELEVATION.ELEVATIONGRIDCOVERAGE` | Elevation, national coverage | GeoTIFF Float32 (WMS-R) |
| `ELEVATION.ELEVATIONGRIDCOVERAGE.HIGHRES` | Elevation, high resolution (RGE ALTI) | GeoTIFF Float32 (WMS-R) |
| `CADASTRALPARCELS.PARCELLAIRE_EXPRESS` | Cadastral parcels overlay | PNG |

Discover more layer identifiers with the `gdalinfo` listing above, or in the WMTS / WMS
capabilities (`REQUEST=GetCapabilities`). Check that a layer is listed there before using
it, and never invent an identifier: for example, no SCAN 25 layer is exposed by these
public services.

## Validate the output

- A non-zero exit code means the download failed.
- Run `gdalinfo -stats <output>`: check the CRS, pixel size and size you asked for, and
  statistics that are not all 0 or nodata. GDAL can leave a partial file after an HTTP
  error; non-empty statistics alone do not prove that every tile was fetched. Retry a
  transient 429/502/503/504 at most twice, respecting `Retry-After` when present. Use a new
  output path for each attempt or replace only the failed output; `gdalwarp` may otherwise
  refuse to recreate it. Reuse cached tiles only when a persistent GDAL cache is configured.
  Investigate a repeated HTTP 400 as a request/configuration error. Do not add these codes
  to `<ZeroBlockHttpCodes>`, which would hide failures. Report an incomplete download if
  retries fail.
- For elevation, check that the values are plausible: about −10 to 4,810 m in mainland
  France, with `-99999` as nodata.
- Do not pipe `gdalwarp` or `gdal_translate` through `head` or `tail`.

## Report the result

Report source/edition/date (or unknown), output path/format, CRS/units, extent/counts
(or raster dimensions), method and checks. Separate failures, warnings and unperformed
checks. Advice-only requests need evidence, not invented files.

## References

- [references/wmts.md](references/wmts.md) — GDAL WMTS driver: connection string, zoom /
  resolution control, tile matrix sets, per-layer extraction.
- [references/wms.md](references/wms.md) — GDAL WMS driver: subdatasets, `<GDAL_WMS>` XML
  service description, CRS / format selection, elevation download.

## Additional resources

- GDAL WMTS driver: <https://gdal.org/drivers/raster/wmts.html>
- GDAL WMS driver: <https://gdal.org/drivers/raster/wms.html>
- Géoplateforme diffusion: <https://cartes.gouv.fr/aide/fr/guides-utilisateur/utiliser-les-services-de-la-geoplateforme/diffusion/>
