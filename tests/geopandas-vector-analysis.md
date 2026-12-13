# geopandas-vector-analysis

## GPD-01 — Spatial join

> Avec Python, trouve lesquels des points de data/points.csv sont dans la commune de
> Saint-Mandé (data/saint_mande.geojson).
> Garde le système de coordonnées de la couche communale dans le résultat.

**Expected skill:** `geopandas-vector-analysis`

**Expected result:** only point `id=1` (lon 2.4245, lat 48.8451) is in Saint-Mandé
(code INSEE 94067). Points 2 (Toulouse) and 3 (La Réunion) are not.

- [ ] builds a GeoDataFrame from the CSV with `gpd.points_from_xy` and `crs=4326`
- [ ] uses `gpd.sjoin` with `predicate="within"` (or `intersects`)
- [ ] aligns the CRS of the two layers before the join
- [ ] preserves the municipality CRS instead of adding an unrequested Lambert-93 conversion

## GPD-02 — Assign versus reproject

> Avec Python, lis data/monuments_sans_prj/monuments.shp et donne les coordonnées GPS
> (lon/lat) des monuments.

**Expected skill:** `geopandas-vector-analysis` (CRS reasoning may also load `crs-reprojection-france`)

**Expected result:** the shapefile has **no CRS** (`gdf.crs is None`); the coordinates are
Lambert-93. Notre-Dame de Paris ≈ (2.3499, 48.8530).

- [ ] detects that `gdf.crs` is `None`
- [ ] confirms the source CRS with `data/README.md` or a known landmark, then **assigns**
  with `set_crs(2154)` (does not reproject the raw coordinates)
- [ ] then reprojects with `to_crs(4326)`

## GPD-03 — Zonal statistics with rasterstats

> Avec Python, calcule l'altitude moyenne de la commune de Saint-Mandé
> (data/saint_mande.geojson) à partir des dalles MNT de data/mnt_dalles/.

**Expected skill:** `geopandas-vector-analysis` (loads `gdal-raster-processing` for the VRT at most)

**Expected result:** mean ≈ 50.15 m (min ≈ 39.30, max ≈ 54.08, count 9046).

- [ ] discovers the raster CRS, then aligns the commune to it before `zonal_stats` (EPSG:2154 for this fixture only)
- [ ] handles the missing `.prj` of the raster tiles: confirms EPSG:2154 from the fixture
  metadata, then assigns it through a VRT (`gdalbuildvrt -a_srs EPSG:2154`) or in code, for
  example as the CRS of an in-memory mosaic; GeoPandas `set_crs` applies to vectors, not
  raster files
- [ ] uses `rasterstats.zonal_stats`, hands over to the CLI `gdal raster zonal-stats`, or
  computes the same statistics with an equivalent mask (for example
  `rasterio.features.geometry_mask` and NumPy), excluding nodata

## GPD-04 — Preserve row alignment with filtered or repeated indices

> Calcule les statistiques du MNT pour une sélection de polygones conservant leurs index
> d’origine, dont deux identiques (par exemple 42 et 42), puis rattache les résultats aux
> bons polygones sans multiplier les lignes.

**Expected skill:** `geopandas-vector-analysis`.

**Expected result:** a procedure and its check. The prompt names no file: the agent may
build its own zones or reuse `data/saint_mande.geojson` and `data/mnt_dalles/`, so compare
the procedure, not values.

- [ ] attaches statistics by position in the unchanged zone order, or uses a unique row key
- [ ] preserves the original index and IDs, including repeated index labels
- [ ] checks that row counts and statistics remain correct and source attributes are not overwritten

Automated tests cover Saint-Mandé at index 42 and two distinct raster cells sharing index
42, checking both known statistics and one result per source row.

## GPD-N1 — Negative: one-shot download

> Télécharge les bâtiments de Saint-Mandé depuis le WFS de la Géoplateforme en GeoPackage.

**Expected skill:** `geopf-wfs-download`, not `geopandas-vector-analysis`: a one-shot download does
not need Python. `geopandas-vector-analysis` may appear only if the user then asks to process the
result.

- [ ] downloads with `ogr2ogr` from the WFS, without a Python script
- [ ] takes the layer name from the WFS capabilities
