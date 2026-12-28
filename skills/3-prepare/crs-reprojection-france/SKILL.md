---
name: crs-reprojection-france
description: Chooses French coordinate reference systems and transforms vectors, rasters, points and heights with GDAL and PROJ. Use when the user wants to reproject data or change its coordinate system, choose an EPSG code for Lambert-93, the CC42–CC50 conic zones, the legacy NTF Lambert zones (extended Lambert II) or the overseas territories, convert GPS coordinates to Lambert-93 or GPS heights to NGF altitudes, diagnose a missing or incorrect projection (a layer without a .prj file or displayed in the wrong place), or choose the projected CRS in which to measure an area, a length or a distance. Load it before assigning or transforming a CRS, even for one command, because it lists what quick runs miss (latitude-longitude axis order, assigning versus reprojecting, missing transformation grids, measurements in degrees or Web Mercator). For a format conversion that keeps the CRS use gdal-vector-processing or gdal-raster-processing.
license: MIT
---

# French coordinate reference systems

Pick the right CRS for French data and reproject vectors, rasters or single points.

Preserve a suitable existing or requested CRS. Lambert-93 is the default recommendation
only when a new projected CRS is needed for a suitable metropolitan-France task and none
was requested. It is never an inferred source CRS or a mandatory intermediate. Accept
other authority codes and full WKT definitions; this skill's French examples do not
restrict GDAL/PROJ to French CRSs. Check area of use, units, datum and task accuracy.

## Prerequisites

Reuse the tools for the selected route: GDAL (`ogr2ogr` for vectors, `gdalwarp` for
rasters, `gdaltransform` for points), PROJ (`cs2cs`/`projinfo`) for coordinate operations,
or pyproj for Python points. User-run commands if missing: `sudo apt install gdal-bin`,
`sudo apt install proj-bin` (Ubuntu/Debian), or `python3 -m pip install pyproj` respectively.
Do not require all three routes. GDAL tools and bindings must use a compatible environment.
Never install software or run interactive setup yourself.

Read the source CRS from metadata. Discover the operation's missing grids with `projinfo`
(or pyproj's `TransformerGroup`) and fetch only those needed; do not download all IGN or
PROJ grids. See [targeted grid downloads](references/pitfalls.md#3-ntf--rgf93-legacy-lambert-i-ii-iii-iv).

## Which EPSG code?

| Use | CRS | EPSG |
|-----|-----|------|
| Mainland France and Corsica, legal projection | RGF93 v1 / Lambert-93 | **2154** |
| Large-scale mainland work, conic zones (CC42 in the south to CC50 in the north) | RGF93 v1 / CC42 … CC50 | 3942 … 3950 |
| GPS, web APIs, GeoJSON | WGS 84 (lon/lat) | 4326 |
| Web map tiles (OpenLayers, Leaflet, MapLibre) | WGS 84 / Pseudo-Mercator | 3857 |
| Mainland geographic coordinates | RGF93 v1 (lon/lat) | 4171 |
| Legacy data (before about 2010) | NTF (Paris) / Lambert zone II, "extended Lambert II" | 27572 |
| Guadeloupe, Martinique | RGAF09 / UTM zone 20N | 5490 |
| French Guiana | RGFG95 / UTM zone 22N | 2972 |
| Réunion | RGR92 / UTM zone 40S | 2975 |
| Mayotte | RGM04 / UTM zone 38S | 4471 |
| Saint-Pierre-et-Miquelon | RGSPM06 / UTM zone 21N | 4467 |

CC zone number = the latitude of the zone centre: CC46 (EPSG:3946) covers 45°N–47°N
(Lyon, Clermont-Ferrand). Check any code with `projinfo EPSG:<code>`.

## Reproject

Vector, with ogr2ogr (use `-s_srs` only if the source has no CRS or a wrong one):

```bash
ogr2ogr -f GPKG -t_srs EPSG:2154 out_l93.gpkg in.shp
```

Raster, with gdalwarp (see the `gdal-raster-processing` skill for resampling and nodata):

```bash
gdalwarp -t_srs EPSG:2154 -r bilinear -co COMPRESS=DEFLATE in.tif out_l93.tif
```

Single points. `gdaltransform` and `ogr2ogr` take **lon lat**, but `cs2cs` follows the
EPSG axis order, which is **lat lon** for EPSG:4326:

```bash
echo "2.3522 48.8566" | gdaltransform -s_srs EPSG:4326 -t_srs EPSG:2154
echo "48.8566 2.3522" | cs2cs EPSG:4326 EPSG:2154          # lat lon
echo "2.3522 48.8566" | cs2cs -r EPSG:4326 EPSG:2154       # lon lat, with -r
```

Python, with pyproj. Always pass `always_xy=True` to get lon/lat order:

```python
from pyproj import Transformer

to_l93 = Transformer.from_crs("EPSG:4326", "EPSG:2154", always_xy=True)
x, y = to_l93.transform(2.3522, 48.8566)   # (652469.02, 6862035.26)
```

## Quick sanity checks

- Coordinate ranges are clues, not proof: Lambert-93 commonly has X about 100,000 to
  1,250,000 and Y about 6,000,000 to 7,150,000. A Y near 2,000,000 may suggest extended
  Lambert II; small values may be degrees or local projected coordinates.
- Confirm a suspected CRS from the producer's metadata or a known control point before
  assigning it. A misplaced dataset can also have swapped axes or incorrect georeferencing.
- Assigning and reprojecting are different operations. Assigning (`-a_srs`) declares the
  CRS of coordinates that already belong to it and leaves the numbers unchanged: use it
  only to correct CRS metadata, once that CRS is confirmed. Reprojecting (`-t_srs`)
  computes new coordinates in another CRS. `-s_srs <confirmed_source> -t_srs <target>`
  does both: it corrects the source metadata, then transforms the coordinates.

## Validate the output

- Transform a control point whose coordinates you know and compare. For example, Notre-Dame
  de Paris: 2.3499, 48.8530 (EPSG:4326) gives 652296.97, 6861636.36 (EPSG:2154).
- Check the output extent (`ogrinfo -so`, `gdalinfo`) against the usual ranges of the
  target CRS (see *Quick sanity checks*).
- Read axis units from the CRS: projected coordinates may be metres, feet or other linear
  units; EPSG:4326 and 4171 use degrees. Convert linear units and squared area units
  explicitly. Never report angular or Web Mercator planar measurements as ground metrics.

## Report the result

Report source/edition/date (or unknown), output path/format, CRS/units, extent/counts
(or raster dimensions), method and checks. When a CRS was missing or wrong, say whether it
was assigned or reprojected, and explain the difference to the user. Separate failures,
warnings and unperformed checks. Advice-only requests need evidence, not invented files.

## References

- [references/pitfalls.md](references/pitfalls.md) — axis order, assigning versus
  reprojecting, NTF → RGF93 grids, RGF93 v1/v2b, altitudes (NGF-IGN69, IGN78), Web Mercator
  distortion.
- [references/overseas.md](references/overseas.md) — CRS, geographic and vertical systems for
  each overseas territory.

## Additional resources

- PROJ `cs2cs`: <https://proj.org/apps/cs2cs.html>
- IGN geodetic systems: <https://geodesie.ign.fr/>
- EPSG registry: <https://epsg.org/>
