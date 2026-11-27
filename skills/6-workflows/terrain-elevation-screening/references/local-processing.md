# Local processing

Run in a new output directory with the prepared `dem_metric.tif` and `aoi_metric.gpkg`
described in [source selection](sources.md). Resolve relative input paths or use absolute
paths; do not overwrite existing results. Set `RES_M` to the verified DEM cell size and
`Z_MIN_M`, `Z_MAX_M` to the user's finite numeric bounds, with minimum ≤ maximum.
This example implements an **inclusive interval**. For an upper bound alone, remove the
lower comparison; negative terrain elevations are valid. Change `<`/`<=` only to match the
request. These variables are numbers, never arbitrary expressions copied into a command.

## Clip elevations

The prepared DEM is already on the analysis grid, and the clip keeps it: same cell size
and cell boundaries, each value at its own coordinates. The script widens the AOI extent
to whole DEM cells counted from the DEM's own origin, writes that window to
`clip_grid.opt`, and stops unless the DEM is north-up with square `RES_M` cells.
`aoi_metric.gpkg` must use the CRS of `dem_metric.tif`: the window is computed from its
extent, and the script stops when the two do not overlap. Do not
clip with `-tr`/`-tap` instead: `-tap` snaps to multiples of the cell size, so on any other
origin (ASC corners offset by half a cell, an extract whose bounding box came from the AOI)
nearest-neighbour sampling moves values by up to half a cell and can blank or lose edge
rows and columns. Plain `-crop_to_cutline` keeps the grid but can round the window inward
and drop edge cells of the AOI. `-9999` is an output sentinel here, not an assumed source
missing-value code; check it lies outside the source's valid range. GDAL uses the source's
declared mask/nodata.

```bash
export GDAL_PAM_ENABLED=NO
python3 - "$RES_M" <<'EOF'
import json, math, re, subprocess, sys
def tool(*args):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE, text=True).stdout
dem = json.loads(tool("gdalinfo", "-json", "dem_metric.tif"))
x0, dx, rx, y0, ry, dy = dem["geoTransform"]
if rx or ry or not (math.isclose(dx, float(sys.argv[1])) and math.isclose(-dy, dx)):
    raise SystemExit("dem_metric.tif is not a north-up grid of RES_M square cells")
xmin, ymin, xmax, ymax = map(float, re.search(
    r"^Extent: \(([^,]+), ([^,)]+)[^)]*\) - \(([^,]+), ([^,)]+)",
    tool("ogrinfo", "-so", "aoi_metric.gpkg", "aoi"), re.M).groups())
# Widen the AOI extent to whole DEM cells, counted from the DEM origin, not from zero.
left, right = math.floor((xmin - x0) / dx + 1e-9), math.ceil((xmax - x0) / dx - 1e-9)
top, bottom = math.floor((ymax - y0) / dy + 1e-9), math.ceil((ymin - y0) / dy - 1e-9)
columns, rows = dem["size"]
if right <= 0 or bottom <= 0 or left >= columns or top >= rows:
    raise SystemExit("aoi_metric.gpkg does not overlap dem_metric.tif: check that both use the same CRS")
with open("clip_grid.opt", "w") as grid:
    print("-te", x0 + left * dx, y0 + bottom * dy, x0 + right * dx, y0 + top * dy,
          "-tr", dx, -dy, file=grid)
EOF
gdalwarp --optfile clip_grid.opt -cutline aoi_metric.gpkg -cl aoi -r near -ot Float32 \
  -dstnodata -9999 -co COMPRESS=DEFLATE dem_metric.tif elevation.tif
```

Use pixel-centre inclusion, not `CUTLINE_ALL_TOUCHED`. Small/narrow polygons may contain
no pixel centres: report insufficient grid support, not absence of qualifying terrain.
Cells of the window outside the AOI or the DEM coverage stay unknown (`-9999`).

## Altitude-only mask

```bash
gdal_calc.py -A elevation.tif \
  --calc="(A >= $Z_MIN_M) & (A <= $Z_MAX_M)" \
  --type=Byte --NoDataValue=255 --co=COMPRESS=DEFLATE --outfile=selection.tif
```

The mask is `1` selected, `0` valid but rejected, `255` unknown or outside the AOI.
Keep default nodata propagation; do not use `--hideNoData` or set nodata to zero.

## Optional slope mask

Use this **instead of** the altitude-only mask when a slope limit was supplied. Set
`SLOPE_MAX_DEG` to that limit in degrees (0–90). Derive Horn slope on the surrounding DEM
before clipping, in metre x/y/z units with scale 1. `gdaldem` keeps the DEM grid, so the
slope is clipped with the window of the elevations, `clip_grid.opt`. No `-compute_edges`:
missing neighbours and outer edges stay unknown. The commands follow [gdaldem](https://gdal.org/en/stable/programs/gdaldem.html).

```bash
gdaldem slope dem_metric.tif slope_full.tif -s 1 -alg Horn -co COMPRESS=DEFLATE
gdalwarp --optfile clip_grid.opt -cutline aoi_metric.gpkg -cl aoi -r near -ot Float32 \
  -dstnodata -9999 -co COMPRESS=DEFLATE slope_full.tif slope.tif
gdal_calc.py -A elevation.tif -B slope.tif \
  --projectionCheck --extent=fail \
  --calc="(A >= $Z_MIN_M) & (A <= $Z_MAX_M) & (B <= $SLOPE_MAX_DEG)" \
  --type=Byte --NoDataValue=255 --co=COMPRESS=DEFLATE --outfile=selection.tif
```

For a percent limit, use `gdaldem slope -p`, name the output/parameter accordingly and
report percent. Do not compare a percent threshold to degree values. Verify dimensions,
CRS, origin and pixel size of both clipped rasters before interpreting the mask.
The [calculator](https://gdal.org/en/stable/programs/gdal_calc.html) propagates missing
input elevations/slopes. Slope describes the local raster neighbourhood, not an aircraft
footprint or subpixel roughness.

## Candidate polygons

Set `MIN_AREA_M2` to the requested minimum, or `0` for no area filter. Polygonize using
default four-neighbour connectivity, so cells touching only at a corner do not form a
single candidate. The [polygonizer](https://gdal.org/en/stable/programs/gdal_polygonize.html)
omits nodata; explicitly retain only class 1. Clip pixel footprints to the exact AOI before
measuring/filtering area. These generated layers use the known geometry column `geom`.

```bash
gdal_polygonize.py selection.tif -f GPKG classes.gpkg classes selected
ogr2ogr -f GPKG candidates_clipped.gpkg classes.gpkg classes \
  -nln candidates -where 'selected = 1' -clipsrc aoi_metric.gpkg -clipsrclayer aoi
ogr2ogr -f GPKG candidate_parts.gpkg candidates_clipped.gpkg -nln candidates -explodecollections
ogr2ogr -f GPKG candidates.gpkg candidate_parts.gpkg -nln candidates \
  -dialect SQLite -sql "SELECT *, ST_Area(geom) AS area_m2 FROM candidates WHERE ST_Area(geom) > 0 AND ST_Area(geom) >= $MIN_AREA_M2"
```

Keep holes and narrow passages; do not smooth, bridge or dissolve disjoint patches to
meet an area requirement. Exact clipping can split one raster component, so the recipe
splits multipart features **before** the area test and calculates area per part.
A sufficient area alone does not establish sufficient width or a usable
footprint. The raster records the altitude/slope screen before the vector area filter;
report that distinction. Deliver `candidates.gpkg`, not the temporary class-0 polygons.

## Coverage and result checks

```bash
gdalinfo -json -stats elevation.tif
gdalinfo -json -stats selection.tif
ogrinfo -so -al candidates.gpkg
```

For an all-nodata raster, `gdalinfo -stats` may report no valid pixels; investigate coverage
and record insufficient data. An empty GeoPackage layer is an expected result when no
valid cells meet the criteria, not a reason to relax them.

Rasterize `aoi` with pixel-centre inclusion onto a copy of the selection grid (byte band,
initial value 0, burn 1). Count only those AOI pixels: outside cells must not inflate the
missing-data rate. Report valid elevation / AOI cells, selected/rejected/unknown mask
counts and, when relevant, valid elevation cells missing a valid slope. For larger grids,
count in blocks. Verify mask codes and finite input/output values with the declared nodata
excluded. Do not use `STATISTICS_VALID_PERCENT` of the bounding rectangle as AOI coverage.

Check candidate geometries, CRS and containment in the exact AOI; compare summed area to
selected cell count × cell area, allowing reductions for AOI clipping and minimum area.
Check that `elevation.tif` keeps the DEM grid: the `geoTransform` of `gdalinfo -json` has
the cell size of `dem_metric.tif`, with origins a whole number of cells apart.
Check representative selected and rejected cells against the original values and thresholds.
Report min/max/mean elevation over valid AOI cells and any slope range, without statistics
over nodata. Keep resolution separate from horizontal/vertical accuracy and record any
unknown metadata. Include source identifiers, dates, numeric criteria and comparison
operators, nodata policy, connectivity, coverage and the files actually reopened.
