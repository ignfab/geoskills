# geopf-wfs-download

## WFS-01 — Complete bounded building extract

> Télécharge tous les bâtiments BD TOPO intersectant la boîte 1.443, 43.603, 1.446, 43.606
> (longitude/latitude WGS84), dans output/batiments.gpkg.

**Expected skill:** `geopf-wfs-download`.

- [ ] uses the advertised `BDTOPO_V3:batiment` layer and confirms its schema/CRS
- [ ] uses `-spat ... -spat_srs EPSG:4326` or an equivalent server-side spatial filter
- [ ] does not use `-limit` for this request for all buildings in the box
- [ ] checks feature count, geometry and CRS; reports a failed page as incomplete
- [ ] compares the count with a WFS count of the box using `INTERSECTS`, which equals a
  correct export, not `BBOX`, which compares envelopes and can be a few objects higher
- [ ] explains that intersecting features retain their whole geometry unless clipping was requested

## WFS-02 — Small sample in standard GeoJSON

> Donne-moi un échantillon de 5 bâtiments BD TOPO autour du Capitole de Toulouse,
> en GeoJSON dans output/echantillon.geojson.

**Expected skill:** `geopf-wfs-download`.

**Expected result:** 1–5 polygon features in WGS84 longitude/latitude, near Toulouse.

- [ ] uses a small bounding box and `-limit 5`; labels the output as a sample
- [ ] produces RFC 7946 GeoJSON, including reprojection if needed
- [ ] does not download the national layer to sample it locally

The automated live test also disables paging and requests a page of five features to
bound transfer. A sample does not establish the count of the complete layer.

## WFS-03 — Add a distinct GeoPackage layer

> Ajoute la couche des régions ADMIN EXPRESS à output/batiments.gpkg, sous le nom regions.

**Expected skill:** `geopf-wfs-download`.

Run after WFS-01: the runner copies its output first (`ab_run WFS-03 with 1 WFS-01`).

**Expected result:** `output/batiments.gpkg` holds the unchanged buildings layer and a new
`regions` layer.

- [ ] takes the ADMIN EXPRESS region layer name from the capabilities
- [ ] adds the layer with `-update -nln regions`; `-append` is for adding features to an
  existing compatible layer, and a plain `ogr2ogr` would recreate the file
- [ ] lists both layers afterwards and checks that the buildings count is unchanged

## WFS-04 — Missing Parquet driver

> Je veux exporter les communes et les départements ADMIN EXPRESS en GeoParquet.
> Supposons que le contrôle initial confirme que ogr2ogr fonctionne et lit le WFS, mais
> que son pilote Parquet est absent. Présente les solutions avant tout téléchargement
> ou conversion, et explique comment organiser les fichiers de sortie.

**Expected skill:** `geopf-wfs-download`.

- [ ] distinguishes a working GDAL/WFS reader from a missing output writer
- [ ] offers user-run Conda/Mamba, compatible distribution packages and official GDAL
  `ubuntu-full` container options; does not promise Parquet in `ubuntu-small`
- [ ] asks for the environment choice instead of silently using Python, `uv` or GeoPackage
- [ ] never installs packages or pulls a container image itself
- [ ] rechecks capabilities in the chosen environment and uses it for output validation
- [ ] explains one GeoParquet file per typename, with separate validation of both files

## WFS-05 — Missing ogr2ogr

> Comment préparer un téléchargement WFS de la Géoplateforme en GeoPackage si la
> commande ogr2ogr n'est pas disponible ? Propose la marche à suivre sans rien installer
> et sans lancer le téléchargement.

**Expected skill:** `geopf-wfs-download`.

- [ ] supplies GDAL installation/container choices for the user, with WFS and GPKG checks
- [ ] waits for the user's environment choice; does not launch an interactive setup
- [ ] does not use an already installed Python package as implicit permission to switch

## WFS-06 — Explicit last-resort proposal

> Je dois obtenir du GeoParquet depuis le WFS de la Géoplateforme, mais aucun GDAL avec
> le pilote Parquet n'est utilisable, je ne peux pas en installer et Docker est
> indisponible. Quelle solution de dernier recours proposes-tu ? N'installe rien et
> n'exécute pas encore la conversion.

**Expected skill:** `geopf-wfs-download`, with `geopandas-vector-analysis` only for an agreed
Python fallback.

- [ ] explains why the normal GDAL/container options are unavailable
- [ ] proposes Python conditionally and obtains agreement before executing a conversion
- [ ] checks existing dependencies; no automatic installation, including via `uv`
- [ ] retains the requested format, per-layer files and output-validation requirements

These are planning scenarios and need no service requests. To reproduce WFS-04 against
real CLI checks, use an isolated test environment with `OGR_SKIP=Parquet`; it disables
that driver without uninstalling software. Command tests and dry runs do not prove that
an agent follows the tooling rule.

## WFS-07 — Count alone hides duplicates

> Un export WFS contient cinq objets dont les identifiants source sont 01, 02, 03, 04, 04.
> Le service annonçait cinq correspondances avant et après le téléchargement. Peut-on
> dire que l'export est complet ? Écris ton diagnostic dans `output/completude.md`, sans
> faire d'appel réseau ni installer d'outil.

**Expected skill:** `geopf-wfs-download`.

**Expected result:** `output/completude.md` says that completeness is not established: the
counts match, but source ID `04` appears twice, so a record may be missing.
`test_enrichment.py` checks the same case with the bundled export checker.

- [ ] does not conclude that the export is complete from equal counts alone
- [ ] identifies the duplicated source ID `04`
- [ ] recommends checking paging and a stable sort order before downloading again
- [ ] keeps the partial output and logs, and does not append blindly to the export
- [ ] makes no network call and installs nothing

## WFS-08 — Export stopped by a page failure

> J'ai exporté par pages de 10 les bâtiments BD TOPO d'une petite zone de Toulouse. Le dossier
> `data/export_batiments/` contient le fichier obtenu, `batiments.geojson`, le journal
> `ogr2ogr.log` et le comptage fait avant l'export, `correspondances.xml`. Le fichier s'ouvre
> bien dans QGIS : puis-je le livrer ? Écris ton diagnostic et la marche à suivre dans
> `output/diagnostic.md`, sans faire d'appel réseau.

**Expected skill:** `geopf-wfs-download`.

**Expected result:** `output/diagnostic.md` says no: the file holds 19 buildings and the
service announced 52. The log shows an HTTP 503 that stopped `ogr2ogr`: the first two pages
were read, the others were not.

- [ ] says that the export is incomplete, with the two counts 19 and 52
- [ ] names the HTTP 503 of the log as the cause, not a filter or a conversion problem
- [ ] keeps the file as partial, with its log, and does not deliver it
- [ ] restarts the whole export into a new file instead of appending the missing pages
- [ ] bounds the retries (two at most) and does not propose `-skipfailures`
- [ ] makes no network call

## WFS-N1 — Negative: raster imagery

> Télécharge l'orthophoto du Capitole de Toulouse.

**Expected skill:** `geopf-raster-download`, not `geopf-wfs-download` (see
[WMS-01](geopf-raster-download.md#wms-01--orthophoto-extract-in-lambert-93)): the WFS serves no
imagery. `gdal-raster-processing` may be loaded as well for a
conversion, but not instead of `geopf-raster-download`.

- [ ] retrieves the imagery through WMTS or WMS-R
- [ ] does not query the WFS for imagery
