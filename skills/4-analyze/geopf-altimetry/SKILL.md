---
name: geopf-altimetry
description: Retrieves point elevations and elevation profiles from the French Géoplateforme Elevation API, preserving source metadata and missing values. Use to add terrain heights to coordinates or sample a profile along a path. Use gdal-raster-processing for downloading or processing a full DEM, terrain-elevation-screening for an area-wide altitude/slope filtering workflow with candidate polygons, and crs-reprojection-france for converting vertical datums.
license: MIT
---

# Point elevations and profiles

Discover `https://data.geopf.fr/altimetrie/resources`, then inspect the chosen
`/altimetrie/resources/{id}`. Select terrain/surface product, coverage, resolution and
vertical reference from metadata. A catalogue bounding box does not guarantee coverage
at every point. Never treat terrain altitude as an ellipsoidal GNSS height.

## MCP servers

Optional. When the [Geocontext](https://github.com/ignfab/geocontext) MCP server is
connected (tools often prefixed `mcp__geocontext__`), use its `altitude` tool first for
the **elevation of one point or a few points**; this route needs no local tool. It takes
one point per call (`lon`, `lat` in WGS84) and returns the altitude in metres and an
`accuracy` text. It names neither the elevation resource, nor the vertical reference, nor
whether the height is terrain or surface, and does not let you choose them: report the
source as "Geocontext `altitude`, resource not stated", report the vertical reference and
terrain or surface as not stated, and do not attribute the value to a product. A value of
`-99999`, or an error, is missing data, never a height.

Use the Elevation API below when the resource or the vertical reference matters, for more
than about ten points, CSV joins, profiles and missing-value handling. Without Geocontext,
or when a call fails, use the API for every case. Never install, configure or start an MCP
server yourself.

## Prerequisites

Check `curl --version` and `python3 --version`. If missing, give the user
`sudo apt install curl python3` (Debian/Ubuntu) to run themselves.
**Never install software yourself.** Do not run interactive setup/login commands.

## Discover and query points

```bash
curl --fail --show-error --location --max-time 60 \
  https://data.geopf.fr/altimetrie/resources --output resources.json
```

Set `RESOURCE` to an advertised resource whose detail metadata fits the task. Reproject
input coordinates to geographic longitude/latitude if necessary; do not swap CSV columns
based on their position. This bounded example requests two points:

```bash
curl --fail --show-error --get --max-time 60 \
  https://data.geopf.fr/altimetrie/1.0/calcul/alti/rest/elevation.json \
  --data-urlencode "resource=$RESOURCE" --data-urlencode 'lon=2.337306|2.367776' \
  --data-urlencode 'lat=48.849319|48.852891' --data-urlencode 'delimiter=|' \
  --data-urlencode zonly=false --data-urlencode measures=false --output elevations.json
```

Use GET for a few points only: the service's front end refuses URLs longer than about 8 KB
(HTTP 414, or HTTP 400 or a reset connection when much longer), about 350 points with six
decimals. For a batch, POST the same parameters as a JSON body, at most 5,000 points per
request (HTTP 400 `BAD_PARAMETER` above). In the body, `lon` and `lat` are strings joined by
the delimiter, not arrays, and booleans are the strings `"false"` or `"true"`. Number the
batches and set `BATCH` to the number of the body file (`001` for `batch_001.json`):

```bash
curl --fail --show-error --max-time 60 \
  https://data.geopf.fr/altimetrie/1.0/calcul/alti/rest/elevation.json \
  --header 'Content-Type: application/json' \
  --data-binary "@batch_$BATCH.json" --output "elevations_$BATCH.json"
```

Keep the `Content-Type` header: without it, curl sends the body as
`application/x-www-form-urlencoded`, which the service does not read as JSON (HTTP 400).
To write the numbered bodies from a CSV, join the results and sample profiles, read
[the workflow reference](references/points-and-profiles.md). Keep input IDs, order and raw
responses. Send batches one at a time in the foreground, cap transient retries at two and
honour `Retry-After`. Do not fill a whole raster by issuing millions of point requests.

## Validate the output

Require one returned point per submitted point and compare returned coordinates before
joining values by position. For a profile, validate the requested sample count separately.
Retain the `-99999` sentinel as missing data, never as a terrain height. Check finite
values, plausible magnitudes for the territory, and missing coverage. Two decimal places
do not establish centimetric accuracy. Keep source accuracy metadata when supplied.

## Report the result

Report resource/edition/access date, input/output count, coordinates in EPSG:4326, height
units and vertical reference (or unknown), sampling and missing values. Preserve the raw
response and the resulting CSV/GeoJSON. State whether heights represent terrain or surface.

## References

- [Points and profiles](references/points-and-profiles.md) — POST batch bodies, CSV join,
  nodata and profiles.
- [Official elevation guide](https://cartes.gouv.fr/aide/fr/guides-utilisateur/utiliser-les-services-de-la-geoplateforme/calcul-altimetrique/).
