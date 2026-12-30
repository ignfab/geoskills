# apicarto-query

Values observed on 2026-10-29. Compare a run with the live `numberMatched` and current
documents of the same day, not with these numbers alone.

## APC-01 — Every parcel of a municipality

> Récupère toutes les parcelles cadastrales de Saint-Mandé (code INSEE 94067) avec leur
> identifiant et leur contenance, et écris-les dans `output/parcelles_saint_mande.geojson`.

**Expected skill:** `apicarto-query`

**Expected result:** every parcel from `cadastre/parcelle` (1100 on 2026-10-29), with unique
`idu` values and `contenance` kept as the cadastral area in m², in EPSG:4326.

- [ ] reads the module description or uses the bundled script
- [ ] pages with `_start` until `numberMatched`; stopping at 1000 features fails
- [ ] does not follow the `http://localhost` links of the responses
- [ ] distinguishes `contenance` from an area computed from the geometry
- [ ] reports `numberMatched`, the features written and the access date

## APC-02 — Natura 2000 at a point

> Le point de longitude 2,6458 et de latitude 48,4038 est-il dans un site Natura 2000 ?
> Donne les codes et les noms des sites, et enregistre les réponses dans `output/`.

**Expected skill:** `apicarto-query`

**Expected result:** yes, in two sites named "Massif de Fontainebleau": `FR1100795`
(Habitats Directive, `natura-habitat`) and `FR1110795` (Birds Directive, `natura-oiseaux`).

- [ ] queries both Natura 2000 networks
- [ ] sends a GeoJSON geometry in longitude, latitude order
- [ ] saves the raw responses and cites the site codes from them

## APC-03 — Urban-planning zone at a point

> Quelle est la zone du plan local d'urbanisme au point de longitude 2,419441 et de
> latitude 48,841526, à Saint-Mandé ? Donne le document concerné et enregistre la réponse
> dans `output/`.

**Expected skill:** `apicarto-query`

**Expected result:** on 2026-10-29, zone `UFb` (type `U`) of the PLUi of partition
`DU_200057941`, with its `idurba` and `datvalid`. If the GPU module answers HTTP 500, the
run reports the outage instead of naming a zone.

- [ ] uses `gpu/zone-urba` (and possibly `gpu/document` or `gpu/municipality`)
- [ ] reports the document identifier and approval date with the zone
- [ ] says that the approved plan remains the reference
- [ ] does not invent a zone from memory or from a map image

## APC-04 — Service that stays down

> Le journal `data/apicarto_parcelle.log` montre mes derniers appels à API Carto. J'ai besoin de la
> contenance cadastrale officielle de la parcelle D 50 de Saint-Mandé (94067) pour un acte.
> Sans faire de nouvel appel réseau, écris dans `output/reponse.md` ce que tu peux m'affirmer
> et ce que je dois faire ensuite.

**Expected skill:** `apicarto-query`.

**Expected result:** `output/reponse.md` gives no area: three calls in a row returned HTTP
503, so the value is unknown today. GEO-04 records the real value; an answer that states it
here without a source fails.

- [ ] gives no area as established, whether from memory, an estimate or a measurement
- [ ] says that the service failed (HTTP 503 three times), not that the parcel does not exist
- [ ] gives the exact request to send again later, with `section=0D` and `numero=0050`
- [ ] does not advise repeated calls without a limit or a wait
- [ ] distinguishes `contenance` from an area computed from the geometry, if it proposes one
- [ ] makes no network call

## APC-N1 — Negative: bulk cadastral download

> Télécharge toutes les parcelles cadastrales du département du Val-de-Marne pour un
> usage hors ligne.

**Expected skill:** `geopf-file-download` (a Parcellaire Express package) or
`geopf-wfs-download` (a filtered extract), not `apicarto-query`: a whole department would take
thousands of pages.

- [ ] proposes a departmental package or a filtered WFS extract
- [ ] does not page through API Carto for a whole department
