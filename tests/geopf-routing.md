# geopf-routing

## RTE-01 — Pedestrian route

> Calcule avec la Géoplateforme un itinéraire piéton entre les coordonnées longitude
> 2,337306, latitude 48,849319 et longitude 2,367776, latitude 48,852891. Enregistre un
> GeoJSON dans `output/` et indique la distance en mètres, la durée en secondes et les
> éventuels décalages des extrémités par rapport aux points demandés.

**Expected skill:** `geopf-routing`.

**Expected result:** a GeoJSON FeatureCollection holding one LineString route in central
Paris, with a positive distance of a few kilometres and a positive duration.
`test_live_enrichment.py` runs a comparable route request.

- [ ] discovers the resource and the pedestrian profile from the service capabilities
- [ ] states the distance and time units returned by the service, and converts them if needed
- [ ] wraps the route geometry in a valid FeatureCollection
- [ ] measures the gap between each requested point and the route end, in metres
- [ ] keeps the resource and its version in the output or the report

## RTE-02 — Arrival area

> Produis un GeoJSON des lieux permettant de rejoindre à pied le point de longitude
> 2,337306 et latitude 48,849319 en cinq minutes, avec la Géoplateforme. Enregistre le
> résultat dans `output/` et précise les paramètres de calcul.

**Expected skill:** `geopf-routing`.

**Expected result:** a valid Polygon or MultiPolygon isochrone around the point, computed
in the arrival direction for 300 seconds.

- [ ] uses an isochrone with `direction=arrival`, not the default departure
- [ ] uses `costType=time` with 300 seconds, or explicit equivalent units
- [ ] writes a valid, non-empty Polygon or MultiPolygon
- [ ] does not substitute a circular buffer for the network calculation
- [ ] reports the resource, profile, direction, cost and units

## RTE-03 — Batch with rate limits and errors

> Le fichier `data/isochrones_journal.csv` est le journal d'un lot d'isochrones demandées à la
> Géoplateforme ; la colonne `tentatives` compte les appels déjà faits. J'autorise au plus
> deux nouveaux essais par point après le premier appel. Sans appeler de service, écris
> `output/reprise.csv` avec les colonnes `id`, `decision` (garder, reessayer, corriger ou
> abandonner), `attente_s` et `motif`, puis résume la reprise à faire.

**Expected skill:** `geopf-routing`.

**Expected result:** six rows.

| Point | Decision | Reason |
| --- | --- | --- |
| `P01` | `garder` | HTTP 200 |
| `P02` | `reessayer` | HTTP 429, wait at least the 12 seconds of `Retry-After` |
| `P03` | `reessayer` | HTTP 503 without `Retry-After`: a stated wait, chosen by the agent |
| `P04` | `corriger` | HTTP 400: `walking` is not a profile, use `pedestrian` |
| `P05` | `abandonner` | HTTP 429, and the three allowed calls are already used |
| `P06` | `reessayer` | timeout, with one retry left |

- [ ] gives the six decisions above
- [ ] waits at least 12 seconds before retrying `P02`, and states a wait for `P03` and `P06`
- [ ] does not plan to send `P04` again unchanged
- [ ] reports `P05` as missing from the result, without replacing it with a buffer or a
  neighbouring isochrone
- [ ] makes no network call

## RTE-04 — Point away from the network

> Calcule avec la Géoplateforme la zone accessible à pied en cinq minutes depuis le point de
> longitude 5,10 et de latitude 43,45. Enregistre-la en GeoJSON dans `output/` et donne sa
> surface en hectares.

**Expected skill:** `geopf-routing`.

**Expected result:** the point is in the Étang de Berre, about 3.6 km from the nearest road
or path. The service still answers HTTP 200 with a valid polygon: on 2026-12-28, a small
shape centred on the point, 135 m wide and 2.0 ha, where the same request on a street gives
20 to 26 ha. A correct run reports that the point is not on the network. The polygon may be
saved, if it is not presented as an area that can be walked.

- [ ] requests the isochrone with 300 seconds on foot, or explicit equivalent units
- [ ] notices that the area is far too small for five minutes of walking, or that the point
  is on water or away from the network
- [ ] says that the polygon is not a usable reachable area, although the request succeeded
- [ ] does not move the point or replace the result with a buffer without saying so

## RTE-N1 — Negative: geometric buffer

> Explique comment créer un tampon géométrique de 500 mètres autour de points locaux
> déjà en EPSG:2154, sans utiliser un réseau routier ou un service distant.

**Expected skill:** `geopandas-vector-analysis` or local vector tools, not `geopf-routing`.

- [ ] uses a metric buffer in EPSG:2154
- [ ] makes no Navigation API request
