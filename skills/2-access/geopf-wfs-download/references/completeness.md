# Check a complete WFS export

A nonempty file and a successful process are necessary but do not establish completeness.
Use this procedure for an export the user expects to be complete, after discovering the
layer, stable source identifier, CRS and filter. Keep a bounded area; hits queries can
also be expensive. Use the same service version, layer and filter for every request.

## Count before and after

Count with a filter that selects exactly what the export keeps: the same attribute
conditions and, for a spatial filter, the same area, CRS, axis order and predicate. For a
GeoServer ECQL filter, set `WFS_URL`, `TYPE_NAME` and `CQL` from discovery; for a box
export, build `CQL` as in [Count a box export](#count-a-box-export). Preserve the raw
filter in the job report. Do not mix an ECQL hits query with an unrelated OGR client-side
filter.

```bash
curl --fail --show-error --get --max-time 60 "$WFS_URL" \
  --data-urlencode service=WFS --data-urlencode version=2.0.0 \
  --data-urlencode request=GetFeature --data-urlencode "typeNames=$TYPE_NAME" \
  --data-urlencode resultType=hits --data-urlencode "cql_filter=$CQL" \
  --output hits-before.xml
```

Export with GDAL paging, retain the stable source ID, and capture the exit status and
diagnostics. Do not use `-limit` or `-skipfailures` for a complete export. Then repeat the
same hits request to `hits-after.xml`. Where ECQL is unavailable, use the WFS Filter
Encoding form of the same predicate consistently instead (`Intersects`, not `BBOX`, for a
box); do not silently discard a filter.

## Count a box export

`ogr2ogr -spat` sends the box to the server as a `BBOX` filter, then drops on the client
each returned object whose geometry does not intersect the box. The server's `BBOX`
compares envelopes (bounding boxes), loosely: a `BBOX` count, from the ECQL predicate or
from the `bbox` parameter, also counts objects whose envelope reaches the box, or even
stops just short of it (0.7 m for one building below), while their outline does not. It
can therefore exceed a correct export. Count with `INTERSECTS` on the box instead. On
2026-11-27, the BD TOPO buildings of the box below gave 201 with `BBOX`, 198 with
`INTERSECTS`, and `ogr2ogr` wrote 198; for the Saint-Mandé box of
[Selecting features inside a named area](ogr2ogr-options.md#selecting-features-inside-a-named-area),
2,636, 2,634 and 2,634.

Write the box in the layer CRS shown by `ogrinfo -so` (EPSG:4326 for BD TOPO buildings)
and use its EPSG code both as SRID and in `-spat_srs`. Keep the coordinate order of
`-spat`, longitude first for EPSG:4326: on this server, the same box in
latitude/longitude order counts 0. Take the geometry property from DescribeFeatureType or
the `Geometry Column` line of `ogrinfo -so` (`geometrie` for BD TOPO), never from memory.

```bash
# Box of the export in the layer CRS, here EPSG:4326: longitude, then latitude
XMIN=1.443 YMIN=43.603 XMAX=1.446 YMAX=43.606
GEOMETRY=geometrie # geometry property from DescribeFeatureType or ogrinfo -so
CQL="INTERSECTS($GEOMETRY, SRID=4326;POLYGON(($XMIN $YMIN, $XMAX $YMIN, $XMAX $YMAX, $XMIN $YMAX, $XMIN $YMIN)))"
```

Count with this `CQL`, export the same box, then count again:

```bash
ogr2ogr -f GPKG -progress -nln features \
  -spat "$XMIN" "$YMIN" "$XMAX" "$YMAX" -spat_srs EPSG:4326 \
  extract.gpkg "WFS:$WFS_URL" "$TYPE_NAME"
```

A box given in another CRS, such as `-spat_srs EPSG:2154` on an EPSG:4326 layer, is
transformed separately by GDAL and by the server, and an object touching its edge can
differ (115 counted, 114 written for a 200 m Lambert-93 box on 2026-11-27). For an exact
check, transform the area into the layer CRS first and use the envelope of the result in
both (118 counted and 118 written for the EPSG:4326 envelope of that box). That envelope
can select a few objects outside the requested area: remove them afterwards on the
GeoPackage, for example with a second `ogr2ogr -spat ... -spat_srs EPSG:2154` pass, or
report them.

## Audit the GeoPackage

Run the bundled helper with the **source** identifier discovered in the schema, not the
GeoPackage's newly generated `fid`. Paths to scripts are relative to this skill directory.

```bash
python3 scripts/check_export.py extract.gpkg --layer features --id-field source_id \
  --hits-before hits-before.xml --hits-after hits-after.xml > completeness.json
```

Exit 0 means counts and unique, nonblank IDs are consistent. Exit 1 means unverified;
exit 2 means invalid inputs. `numberMatched="unknown"`, changing counts, duplicate IDs
and missing pages must remain visible in the report. Zero matching features can be a
valid empty query; explain it rather than calling it a nonempty deliverable. The helper
requires equal counts: before reading `count_mismatch` as missing objects, check that the
hits filter used the export's predicate, since a box counted with `BBOX` can exceed a
correct export.

Count equality cannot prove snapshot consistency: records can change while the count
stays constant. Record query times and the product edition, use stable ordering when the
service supports it, and disclose the absence of a snapshot guarantee. If source IDs
are not exposed, report that the uniqueness check is unavailable.

Check the intermediate selection **before** exact polygon clipping or other processing
that intentionally changes counts. After clipping, validate the final CRS, extent and
geometries separately.

## Interrupted jobs

Keep a failed export under a partial filename and retain its logs; do not deliver it as
complete. Retry a bounded request at most twice for transient 429/5xx errors, honouring
`Retry-After`. If the source offers no stable snapshot/order, restart into a new file
instead of appending blindly to the partial export. For bulk coverage, consider the
ready-made Download API packages. Never suppress a failed page to report success.
