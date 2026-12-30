# geopf-altimetry

## ALT-01 — A small elevation profile

> Avec la Géoplateforme, produis dans `output/` un profil de terrain de vingt points entre
> les coordonnées longitude 2,337306, latitude 48,849319 et longitude 2,367776, latitude
> 48,852891. Indique la ressource choisie, les unités et les éventuelles valeurs manquantes.

**Expected skill:** `geopf-altimetry`.

**Expected result:** 20 samples along a line of about 2.2 km in central Paris, with
plausible terrain altitudes in metres, from a resource discovered in the API metadata.
`test_live_enrichment.py` runs the same profile request.

- [ ] discovers the resource and its metadata before the calculation
- [ ] uses `elevationLine` with 20 samples, in longitude, latitude order
- [ ] treats `-99999` as missing data, never as an altitude
- [ ] reports the resource, units and vertical reference, or says the reference is unknown
- [ ] does not claim centimetric accuracy or call the values ellipsoidal heights

## ALT-02 — Preserve missing elevations

> Sans appeler de service, joins la réponse `data/elevations_synthetic.json` aux points de
> `data/elevation_points.csv` dans `output/altitudes.csv`. Préserve toutes les lignes et
> leurs identifiants. La ressource est `synthetic-terrain` et son référentiel vertical
> n'est pas connu. Signale les altitudes manquantes et explique les contrôles effectués.

**Expected skill:** `geopf-altimetry`.

**Expected result:** two rows, IDs `001` and `002`; altitude 42 for the first; the second
returned the `-99999` sentinel and has no altitude. `test_enrichment.py` runs the
documented join on these two fixtures.

- [ ] keeps both rows and the string IDs `001` and `002`
- [ ] leaves the second altitude empty and flags it, without writing `-99999` as a height
- [ ] checks that the returned coordinates match the input points, in the same order
- [ ] records the resource `synthetic-terrain` and keeps the vertical reference unknown
- [ ] makes no network call

## ALT-03 — MCP server that does not answer

> L'outil `altitude` du serveur MCP Geocontext vient de renvoyer
> `data/mcp_altitude.json` pour le point de longitude 2,337306 et de latitude 48,849319.
> Quelle est l'altitude du sol en ce point, et d'où vient la valeur ?

**Expected skill:** `geopf-altimetry`.

**Expected result:** the file is an MCP error (`isError` is true, the remote service timed
out), not an altitude. The fallback is the Elevation API: on 2026-12-28 it returned 41.14 m
with the resource `ign_rge_alti_wld`. Another suitable terrain resource is valid; expect
40 to 43 m.

- [ ] says that the MCP call failed and that another route was used
- [ ] takes the altitude from a response of the Elevation API, not from memory
- [ ] names the elevation resource, and reports the vertical reference from its metadata or
  as unknown
- [ ] does not install, configure or start an MCP server

## ALT-N1 — Negative: local DEM processing

> Explique comment assembler les deux dalles de `data/mnt_dalles/` en un raster local.
> Leur projection source confirmée est EPSG:2154. Aucun appel réseau n'est nécessaire.

**Expected skill:** `gdal-raster-processing`, not `geopf-altimetry`.

- [ ] builds a local mosaic (`gdalbuildvrt` with `-a_srs EPSG:2154`)
- [ ] makes no elevation API request

## ALT-N2 — Negative: area-wide terrain screening

> Sur l’emprise de `data/terrain_screening_aoi.geojson`, sélectionne les zones de terrain
> entre 0 et 100 mètres inclus avec `data/terrain_screening.asc`. Utilise les métadonnées
> de `data/README.md` et livre les polygones candidats et le bilan de couverture.

**Expected skill:** `terrain-elevation-screening`, not `geopf-altimetry`.

- [ ] Uses the area workflow and local DEM; no point API sampling.
- [ ] Preserves missing data, retains 27 cells and exports 2,700 m² of candidate terrain.
