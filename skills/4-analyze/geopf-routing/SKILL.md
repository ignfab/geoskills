---
name: geopf-routing
description: Calculates routes and reachable areas by travel time or distance using the French Géoplateforme Navigation API, with discovered resources, profiles, units and direction. Use for pedestrian or car itineraries, isochrones and isodistances on the IGN road network. Use geopandas-vector-analysis or other local geometry tools for straight-line buffers or custom network analysis.
license: MIT
---

# Routes and reachable areas

Discover `https://data.geopf.fr/navigation/getcapabilities`. Inspect the selected
resource's `availableOperations` and their `availableParameters`: profiles, optimization,
units and constraints differ by operation/resource. Never assume a resource from an old
example is still available. The API describes modelled network travel, not live traffic.

## MCP servers

Optional. When the [Geocontext](https://github.com/ignfab/geocontext) MCP server is
connected (tools often prefixed `mcp__geocontext__`), locate named places with its
`geocode` tool first. The first `geocode` candidate can be a namesake elsewhere or another
object of the right municipality: check `fulltext` and `kind` as well as `city` and
`zipcode`. When they do not match, add the postcode to the text, not the department name,
or take another candidate. When its tool list also offers the tools below (version 0.10 or
later), use them first when no geometry is needed:

- `distance` gives the distance in metres between two points. Its default `profile` is
  `spherical`, a straight line, like `ellipsoidal`: pass `car` or `pedestrian` for a
  distance on the road network, which also returns an estimated travel time in minutes.
  Say which profile and `optimize` value were used (`time` by default: the fastest route,
  not the shortest), and that the tool states neither the routing resource nor the snapped
  points.
- `gpf_count_features` or `gpf_get_features` with `travel_time_filter` (`lon`, `lat`,
  `minutes`, `profile`) counts or lists the objects of a Géoplateforme layer that
  intersect the area reachable from that point (departure only, 120 minutes at most).
  `gpf_get_features` returns 100 objects by default and 5,000 at most: call a list
  complete only when `numberReturned` equals `numberMatched`.

Check an answer before reporting it: no error returned, and a distance and a duration that
are plausible for the two places. Use the Navigation API below for a route geometry or its
steps, an isochrone or isodistance polygon, a chosen resource, constraints, direction and
units. Without these tools, or when a call fails, use the API for every case. Never
install, configure or start an MCP server yourself.

## Prerequisites

Check curl for HTTP examples and Python 3's standard library for response/GeoJSON handling.
Reuse either GDAL or GeoPandas for geometry validity, metric snapping/area and final spatial
validation; do not require both. If missing, give the user only the needed command:
`sudo apt install curl`, `sudo apt install python3`, `sudo apt install gdal-bin`
(Debian/Ubuntu), or `python3 -m pip install 'geopandas>=1.0,<2'` for the Python GIS route.
Discovery and raw response retrieval do not require a GIS stack. If it is unavailable,
report outstanding spatial checks; do not claim fully validated geometry.
**Never install software yourself.** Do not run interactive login/setup commands.

## Discover and calculate a route

```bash
curl --fail --show-error --location --max-time 60 \
  https://data.geopf.fr/navigation/getcapabilities --output capabilities.json
```

Set `RESOURCE` to an advertised resource supporting the requested options. This example
uses geographic longitude,latitude, a pedestrian profile, metres and seconds:

```bash
curl --fail --show-error --get --max-time 60 \
  https://data.geopf.fr/navigation/itineraire \
  --data-urlencode "resource=$RESOURCE" --data-urlencode 'start=2.337306,48.849319' \
  --data-urlencode 'end=2.367776,48.852891' --data-urlencode profile=pedestrian \
  --data-urlencode optimization=fastest --data-urlencode geometryFormat=geojson \
  --data-urlencode distanceUnit=meter --data-urlencode timeUnit=second \
  --data-urlencode getSteps=false --output route.json
```

Use [reachable areas and export](references/reachable-areas.md) for isochrones and saving
GeoJSON. Resolve ambiguous addresses before routing. State constraints and the allowed
snap distance if the task needs it. Run requests in the foreground, cap transient retries
at two and honour `Retry-After`; do not repeatedly retry an unreachable point.

## Validate the output

Check response errors even after HTTP success, resource/profile/units and nonempty
geometry. A route needs a line, positive plausible distance/duration, and endpoints near
the requested locations. Report network snapping and large deviations. A reachable area
needs a nonempty valid polygon/multipolygon, the requested cost, units and direction.
A point far from any road or path still gets HTTP 200 and a small valid polygon: compare
the area with what the cost allows, and report a far smaller one as a point off the
network, not as a reachable area
([how to check](references/reachable-areas.md#points-away-from-the-network)).
Inspect extent/CRS before GeoJSON export; never relabel projected coordinates as WGS84.

## Report the result

Report resource/version/date, input points, profile, optimization or cost/direction,
constraints, output CRS/geometry/count, units and validation. Preserve the raw response.
Do not claim a straight-line buffer, a timetable or real-time traffic result.

## References

- [Reachable areas and export](references/reachable-areas.md) — units, direction and GeoJSON.
- [Official routing guide](https://cartes.gouv.fr/aide/fr/guides-utilisateur/utiliser-les-services-de-la-geoplateforme/calcul-itineraire/).
