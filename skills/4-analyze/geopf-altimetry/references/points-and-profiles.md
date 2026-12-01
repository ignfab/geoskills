# Points and profiles

## Send points in batches

Send CSV coordinates by POST, not GET. The service's front end refuses a GET URL longer than
about 8 KB (HTTP 414, or HTTP 400 or a reset connection when much longer), which is about
350 points with six decimals. A POST request holds at most 5,000 points; above that, the
service answers HTTP 400 `BAD_PARAMETER`.

For an input CSV already in EPSG:4326 with `longitude` and `latitude` columns, read the CSV
as strings, keeping IDs and other attributes, and split its rows into batches of at most
5,000 in row order, numbered from 1. For each batch, where `rows` is its list of input
dictionaries, `number` its number and `resource` comes from discovery, write the JSON body
to its own file (`batch_001.json` for the first batch):

```python
import json
if not 1 <= len(rows) <= 5000:
    raise ValueError("A batch holds 1 to 5,000 points")
body = {"resource": resource, "delimiter": "|", "zonly": "false", "measures": "false"}
for key, column, limit in (("lon", "longitude", 180), ("lat", "latitude", 90)):
    values = [row[column].strip() for row in rows]
    if not all(abs(float(value)) <= limit for value in values):
        raise ValueError("Invalid coordinates")
    body[key] = "|".join(values)
with open(f"batch_{number:03d}.json", "w", encoding="utf-8") as handle:
    json.dump(body, handle)
```

`lon` and `lat` are strings joined by the delimiter, not JSON arrays, and the booleans are
the strings `"false"` and `"true"`: the service rejects a JSON `false`. POST each body with
the command of `SKILL.md`, which sets `Content-Type: application/json`, with `BATCH` set to
the same number (`001` for `batch_001.json`). The response goes to `elevations_001.json`, so
every raw response is kept. Send the batches one at a time.

## Attach point elevations

For each batch, run this check before writing the merged CSV. Here `rows` is the batch's
list of input dictionaries, read as strings, and `response` is its parsed response
(`elevations_001.json` for the first batch), returned with `zonly=false, measures=false`.
Set `resource` and `vertical_reference` from discovery (`unknown` if not established).

```python
import math
elevations = response.get("elevations")
if not isinstance(elevations, list) or len(elevations) != len(rows):
    raise ValueError("Missing or unexpected elevation results")
reserved = {"elevation_m", "elevation_status", "elevation_accuracy", "elevation_resource", "vertical_reference"}
if any(reserved.intersection(row) for row in rows):
    raise ValueError("Output columns already exist")
result = []
for row, point in zip(rows, elevations):
    for source, returned, lower, upper in (("longitude", "lon", -180, 180), ("latitude", "lat", -90, 90)):
        wanted, actual = float(row[source]), float(point[returned])
        if not (math.isfinite(wanted) and math.isfinite(actual) and lower <= wanted <= upper):
            raise ValueError("Invalid coordinates")
        if abs(wanted - actual) > 1e-7:
            raise ValueError("Results are reordered or refer to different points")
    z = float(point["z"])
    if not math.isfinite(z):
        raise ValueError("Invalid elevation")
    result.append(dict(row, elevation_m="" if z == -99999 else z,
                       elevation_status="nodata" if z == -99999 else "ok",
                       elevation_accuracy=point.get("acc", "unknown"),
                       elevation_resource=resource, vertical_reference=vertical_reference))
```

Write `result` with `csv.DictWriter` to a new file only after all batches pass; preserve
failed batches and report the job as partial. For GeoJSON, keep longitude/latitude as
the geometry and altitude/vertical reference as properties unless a compatible vertical
datum is explicitly requested. A third GeoJSON ordinate has ellipsoidal-height semantics
([RFC 7946, section 4](https://www.rfc-editor.org/rfc/rfc7946#section-4)).

## Sample a profile

Use `elevationLine.json` for a connected path, not a list of unrelated survey points.
The following example samples 20 positions along a two-vertex path:

```bash
curl --fail --show-error --get --max-time 60 \
  https://data.geopf.fr/altimetrie/1.0/calcul/alti/rest/elevationLine.json \
  --data-urlencode "resource=$RESOURCE" --data-urlencode 'lon=2.337306|2.367776' \
  --data-urlencode 'lat=48.849319|48.852891' --data-urlencode 'delimiter=|' \
  --data-urlencode sampling=20 --data-urlencode profile_mode=simple \
  --data-urlencode zonly=false --data-urlencode measures=false --output profile.json
```

A path with more vertices than a GET URL holds (about 350 with six decimals) needs a POST
to `elevationLine.json` with the `Content-Type: application/json` header. Build the body
like the batch body above from the path vertices, in order, and add `"sampling"` as a JSON
integer (for example `"sampling": 20`) and `"profile_mode": "simple"`.

Keep the original vertex order, choose sampling from path length and purpose, and verify
the returned point count (20 here), endpoints and elevation/nodata values. The current
documented sampling range is 2–5,000; `accurate` can change sampling behaviour, so use its
schema when requested. Compute chainage in metres using an appropriate projected or
geodesic distance, not Euclidean degrees. Export sample index, coordinates, chainage,
height/status and resource metadata. Exclude nodata from ascent/descent calculations;
sampling and noise affect those aggregates and should be reported.
