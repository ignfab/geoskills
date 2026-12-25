---
name: gdal-raster-processing
description: Inspects, clips, reprojects, resamples, mosaics and converts raster data (GeoTIFF, ASCII grid, DEM, orthophotos, satellite images) with GDAL (gdalinfo, gdalwarp, gdal_translate, gdalbuildvrt, gdaldem), including Cloud Optimized GeoTIFF (COG), hillshade and zonal statistics per polygon. Use when the user names a raster or DEM file (.tif, .asc, .vrt, RGE ALTI, BD ORTHO), even only to report its size, resolution, CRS, nodata or min/max, or wants to clip, reproject, resample, mosaic or convert a raster, build a COG or a hillshade, read a remote raster, or compute zonal statistics (for example the mean elevation per municipality). Load it before the first GDAL command, even for a one-line task, because it lists what quick runs miss (an undeclared CRS, nodata versus a valid zero, the resampling method, grid alignment, compression). For the elevation of a single point or a profile use geopf-altimetry; for altitude thresholds over an area use terrain-elevation-screening.
license: MIT
---

# GDAL raster processing

Handle raster data with the GDAL tools that cover most needs:

| Tool | Use it to |
|------|-----------|
| `gdalinfo` | Inspect a raster: size, CRS, extent, resolution, bands, nodata, statistics |
| `gdalwarp` | Reproject, clip (to a box or a polygon), resample, merge |
| `gdal_translate` | Convert formats, extract a window or bands, rescale, set metadata |
| `gdalbuildvrt` | Build a virtual mosaic from many tiles without copying them |
| `gdal raster zonal-stats` | Statistics per polygon, e.g. mean elevation per commune (GDAL ≥ 3.12) |

For the elevation of a few points, call the Elevation API with `geopf-altimetry` instead
of downloading and sampling a DEM.
For a workflow selecting candidate areas by altitude and optional slope/area criteria,
use `terrain-elevation-screening`.

## Prerequisites

- **GDAL** 3.1 or later (the COG driver was added in 3.1).
- Optional: GDAL ≥ 3.12 for `gdal raster zonal-stats`; GDAL ≥ 3.13 with matching Python
  bindings for `gdal driver cog validate`. Check command availability before using it.
- User-run native CLI command: `sudo apt install gdal-bin` (Ubuntu/Debian) or
  `conda install -c conda-forge libgdal-core`. Only recipes using Python utilities or
  bindings additionally need matching `python3-gdal` (system) or `gdal` (Conda); array
  calculations also need NumPy. Do not upgrade GDAL for an unused optional command.
- If GDAL is missing, give the user the install command and let them run it; do not install
  software yourself.

## Inspect first

Preserve a suitable source grid for clipping, mosaics and conversion. Honour a suitable
requested target CRS; Lambert-93 is only a metropolitan-France fallback when a new
projection is needed. Read pixel units from the CRS, including non-metre units. Transform
zones to the raster CRS for statistics instead of resampling the raster to EPSG:2154.

Always run `gdalinfo` before processing, to learn the CRS, resolution and nodata value:

```bash
gdalinfo mnt.tif
gdalinfo -stats mnt.tif          # also compute min/max/mean/stddev
```

## Most common commands

Metropolitan-France example: reproject to Lambert-93 and clip to a bounding box in the
**target** CRS. Adapt the target and bounds together for another territory/request:

```bash
gdalwarp -t_srs EPSG:2154 -te 650000 6860000 660000 6870000 \
  -r bilinear -co COMPRESS=DEFLATE \
  input.tif output_l93.tif
```

Clip to a polygon (for example a municipality boundary):

```bash
gdalwarp -cutline commune.gpkg -crop_to_cutline -dstnodata -9999 \
  mnt.tif mnt_commune.tif
```

Mosaic tiles (such as RGE ALTI or BD ORTHO tiles) into a VRT, then write a Cloud Optimized
GeoTIFF (continuous data in this example):

```bash
gdalbuildvrt mosaic.vrt tiles/*.tif
gdal_translate -of COG -co COMPRESS=DEFLATE -co RESAMPLING=AVERAGE mosaic.vrt mosaic_cog.tif
```

Statistics per polygon (**the zones must be in the raster CRS**, they are not reprojected):

```bash
gdal raster zonal-stats --stat mean --stat min --stat max \
  --zones communes_l93.gpkg --include-field code_insee \
  -f CSV mnt_l93.tif stats_par_commune.csv
```

The statistics depend on which pixels count. By default, a pixel counts when its centre
falls inside the polygon; `--pixels fractional` weights border pixels by the covered
fraction, and `--pixels all-touched` counts every pixel the polygon touches. State the
rule used in the report, with the pixel count.

## Rules of thumb

- Resampling: `-r near` for categorical data (land cover, classes), `-r bilinear` or
  `-r cubic` for continuous data (elevation, temperature), `-r average` when downsampling
  continuous data and `-r mode` for classes. For categorical COGs, also set
  `-co RESAMPLING=NEAREST` or `MODE` for the overviews.
- Always set a compression (`-co COMPRESS=DEFLATE`, or `-co COMPRESS=JPEG` for RGB
  orthophotos). Otherwise the output can be many times larger than the input.
- Keep nodata consistent: check it with `gdalinfo`, then use `-srcnodata` / `-dstnodata`.
- If the output is expected to exceed 4 GiB, use `-co BIGTIFF=YES`; `IF_SAFER` is a
  heuristic when the final compressed size is uncertain.

## Validate the output

Before reporting a result, run `gdalinfo -stats <output>` and check:

- the CRS, pixel size and extent you asked for (after clipping, close to the extent of the
  polygon);
- the nodata value or mask, valid-data coverage and plausible min/max for the source and
  area. A raster can be entirely valid without a nodata marker; zero can be a valid value.
  Investigate unexpected edge values using the source metadata before changing nodata;
- `LAYOUT=COG` as a quick check when a COG was requested; use the structural validator
  described in [quality checks](references/quality-checks.md) when available.

## Report the result

Report source/edition/date (or unknown), output path/format, CRS/units, extent/counts
(or raster dimensions), method (for zonal statistics, the pixel inclusion rule) and checks.
Separate failures, warnings and unperformed checks. Advice-only requests need evidence, not
invented files.

## References

- [references/quality-checks.md](references/quality-checks.md) — nodata coverage, grids,
  categorical values and COG structure.
- [references/gdalwarp-options.md](references/gdalwarp-options.md) — reprojection, clipping,
  resolution, resampling, nodata, performance and troubleshooting.
- [references/cog-and-vrt.md](references/cog-and-vrt.md) — COG creation options, overviews,
  VRT mosaics, reading remote files with `/vsicurl/`, extracting and converting with
  `gdal_translate`.
- [references/zonal-stats.md](references/zonal-stats.md) — statistics of a raster per
  polygon with `gdal raster zonal-stats` (GDAL ≥ 3.12), options and pitfalls.

To download rasters (orthophotos, elevation) from the Géoplateforme, use
`geopf-raster-download` for map-service extracts or `geopf-file-download` for ready-made files.
For the choice of CRS (Lambert-93, CC zones, overseas territories),
see the `crs-reprojection-france` skill.

## Additional resources

- gdalwarp: <https://gdal.org/programs/gdalwarp.html>
- gdal_translate: <https://gdal.org/programs/gdal_translate.html>
- COG driver: <https://gdal.org/drivers/raster/cog.html>
