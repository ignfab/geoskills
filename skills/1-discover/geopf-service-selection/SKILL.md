---
name: geopf-service-selection
description: Explains the French Géoplateforme (GPF/IGN, data.geopf.fr) services and selects an API by the required output. Use for a service overview, WMS/WMTS/WFS/TMS comparisons, or choosing between dataset discovery, downloads, extraction, geocoding and geographic calculations. For an explicit download, geocoding, elevation or navigation task, use geopf-file-download, geopf-wfs-download, geopf-geocoding, geopf-altimetry or geopf-routing directly.
license: MIT
---

# Géoplateforme service selection

Use this skill to choose a service, not to download every advertised dataset. Start with
the [official service guide](https://cartes.gouv.fr/aide/fr/guides-utilisateur/utiliser-les-services-de-la-geoplateforme/).
The endpoint host is `https://data.geopf.fr`; the paths below are discovery entry points,
not evidence that a particular dataset is available. Work on files already on disk needs
no service: use `crs-reprojection-france` to reproject them and `gdal-vector-processing` or
`gdal-raster-processing` to convert them.

## MCP servers

Optional. Use a connected [Geocontext](https://github.com/ignfab/geocontext) MCP server
first for answers without files: `geocode` (place), `altitude` (point elevation),
`adminexpress`/`cadastre`/`urbanisme`/`assiette_sup` (objects at a point), or
`gpf_search_types`/`gpf_describe_type`/`gpf_count_features`/`gpf_get_features` (WFS types).
Read the connected tool list and [version/limit reference](references/geocontext.md).
File exports, bulk datasets, rasters, profiles, route geometries and reachable areas
use the service table and specialized skills below.

Check errors, place/object identity and plausible values; report the tool and date.
For `geocode`, check `fulltext`, `kind`, `city` and `zipcode`: resolve namesakes with
the postcode, not the department name, or another candidate. Without Geocontext, or
when a call fails, use the table and disclose the fallback.
Never install, configure or start an MCP server yourself.

## Prerequisites

No local software is needed for an explanation. Use web access to read the official
guides and current service metadata when confirming availability.

For optional command-line discovery, check `curl --version`. If missing, give the user
`sudo apt install curl` (Debian/Ubuntu) or `brew install curl` (macOS) to run themselves.
**Never install software yourself.** Do not launch interactive setup or login commands;
ask the user to complete authentication outside the agent when required.

## Choose by the required output

| User needs | Service | Discovery on `https://data.geopf.fr` |
|------------|---------|-------------------------------------|
| Dataset descriptions, provenance, licence and access links | CSW metadata catalogue | `/csw`, CSW 2.0.2 `GetCapabilities`, then paginated `GetRecords` |
| A map image with a chosen extent, size and supported CRS | WMS-R for raster sources; WMS-V for vector sources | `/wms-r` or `/wms-v/ows`, WMS `GetCapabilities` |
| Fast display of precomputed image tiles | WMTS | `/wmts`, WMTS `GetCapabilities` |
| Vector tiles with client-side styling | TMS | `/tms/1.0.0`, then layer `metadata.json` |
| Queryable vector geometries and attributes | WFS | `/wfs/ows`, WFS `GetCapabilities`, then `DescribeFeatureType` |
| Ready-made dataset archives or tiles for offline work | Download API | `/telechargement/capabilities` (paginated Atom feed) |
| A custom vector export by tables, fields, extent, CRS and format | Extraction API (authenticated, OGC API Processes) | `/extraction`; accessible data via the warehouse API |
| Coordinates from an address, place or parcel, or reverse lookup | Geocoding | `/geocodage/getcapabilities` |
| Suggestions while typing an address or place | Autocomplete | `/geocodage/completion/getcapabilities` |
| Point elevations or an elevation profile | Elevation API | `/altimetrie/resources` |
| A route between locations | Routing API | `/navigation/getcapabilities` |
| Parcels, urban-planning zones, protected areas or RPG parcels at a point or in an area | API Carto (IGN, another host) | `https://apicarto.ign.fr/api/doc/<module>.yml` |
| A reachable area by travel time or distance | Isochrone/isodistance API | `/navigation/getcapabilities` |
| Conformance of an archive to a supported data standard | Validation API (authenticated) | `/validation/swagger-ui/index.html` |

For searching published offerings or inspecting usage statistics, see the
[search and processing reference](references/search-and-processing.md). Dataset search
and CSW metadata discovery are distinct from looking up an address with the geocoder.

WMS-V still returns **images**, not an editable vector dataset. WFS returns features;
TMS returns zoom-dependent vector tiles, not a substitute for a complete analysis
dataset. WMTS uses advertised tile grids, not an arbitrary output extent/resolution.
For numeric elevations, choose the elevation API or a documented numeric raster
resource, not a coloured relief image.

## Workflow

1. Identify the deliverable (display or analysis, files, coordinates, calculation or
   validation), area, volume, CRS/format and access; ask only about missing choices that
   change the service. Use the table to choose a service; compare bulk downloads and
   extraction before nationwide WFS.
2. Read the relevant reference and current official schema. Discover layers, fields,
   resources, formats, CRSs, coverage and limits; check dataset licence/access separately.
   Do not infer availability from an endpoint alone.
3. Hand off to an available `geopf-wfs-download`, `geopf-raster-download`, `geopf-geocoding`,
   `geopf-file-download`, `geopf-altimetry`, `geopf-routing` or `apicarto-query`.
   WMS-V/TMS are in the delivery reference; other services use their official schema.
   Do not install missing skills.
4. Return the service, expected output, discovery URL, access/volume caveats and the next
   skill or official guide. An overview alone needs no data request.

## Minimal discovery commands

Run only the discovery needed for the task. These requests do not export user data:

```bash
curl --fail --show-error --location --max-time 60 \
  --output wfs-capabilities.xml \
  'https://data.geopf.fr/wfs/ows?SERVICE=WFS&VERSION=2.0.0&REQUEST=GetCapabilities'
```

```bash
curl --fail --show-error --location --max-time 60 \
  --output navigation-capabilities.json \
  'https://data.geopf.fr/navigation/getcapabilities'
```

```bash
curl --fail --show-error --location --max-time 60 \
  --output download-capabilities.xml \
  'https://data.geopf.fr/telechargement/capabilities?page=1&limit=10'
```

Choose unused output paths. Inspect the saved response; HTTP success alone is not
validation. Downloads must stay in the foreground with progress visible (`-progress`
where available); never pipe them through `head` or `tail`.

## Validate the output

- Advice: verify the requested output matches the service; cite the official guide and
  distinguish documented capabilities from live availability. Report unreachable metadata.
- Discovery: require nonempty, parseable XML/JSON of the expected type, not HTML or an
  API/OGC error. Verify resource, coverage, formats and CRSs; an empty list is inconclusive.
- Data/calculations: apply the specialized checks for nonempty output, CRS/axis order,
  extent/count, units, plausible values and nodata. A sample/first page is not complete.
- Asynchronous jobs: require completion and inspect the output. HTTP 200, a job ID or a
  finished validation job alone proves neither completeness nor conformance.

## Report the result

Report the recommended service, metadata source/access date, expected output and next
operation. Distinguish documented capabilities from requests actually tested. If files
were produced, report their paths, CRS, extent/counts and checks; keep unknown metadata
explicit. An advice-only request needs no fabricated file or validation result.

## References

- [Data delivery](references/data-delivery.md): WMS-R/V, WMTS, TMS, WFS, downloads and extraction.
- [Search, calculations and validation](references/search-and-processing.md): CSW, dataset
  search, geocoding, elevation, navigation, validation, usage statistics and access.
- [Geocontext MCP server](references/geocontext.md): tools by need, their limits, names by
  version and the skill to use instead.
