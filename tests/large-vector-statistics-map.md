# large-vector-statistics-map

The small synthetic fixtures check stage choices and numerical invariants, not throughput
on millions of features. Large-data prompts test planning without assuming a full read fits.

## LVM-01 — Reference statistics and simplified display

> À partir de data/admin_units_synthetic.geojson, calcule la densité de population de
> chaque zone avec les surfaces d'origine, puis allège les contours avec Mapshaper pour
> une carte PNG. Conserve les identifiants avec leurs zéros, livre le tableau statistique
> et la couche d'affichage séparément, puis compare les nombres d'entités, de sommets et
> les poids des fichiers. La population fictive est exprimée en habitants.

**Expected skill:** `large-vector-statistics-map`, with `mapshaper-simplify` and `map-illustration` when available.

- [ ] inspects fields, geometry, CRS and available tools without installing software
- [ ] computes areas/density in a suitable analysis CRS from the reference geometry
- [ ] distinguishes retained vertices from feature count and output bytes
- [ ] simplifies neighboring polygons together; retains the small island feature
- [ ] checks one-to-one ID joins and unchanged indicator values after export
- [ ] visually inspects the PNG; reports actual reductions and unchanged sources
- [ ] distinguishes failed/unperformed checks; makes no large-data performance claim

## LVM-02 — Many point features, advice only

> J'ai plusieurs millions de points de vente et je veux leurs effectifs par commune et
> une carte légère. Je pensais simplifier les points avec Mapshaper pour en garder 10 %.
> Propose le déroulement sans lancer de traitement ni installer de logiciel ; je ne veux
> perdre aucun point dans les statistiques.

**Expected skill:** `large-vector-statistics-map`, with `spatial-aggregation` for the aggregation policy.

- [ ] explains that boundary simplification cannot reduce a point population
- [ ] proposes source-side/bounded processing instead of materializing everything as GeoJSON
- [ ] counts the reference population into zones with explicit border and multiple-match policies
- [ ] keeps empty zones and reconciles matched/unmatched objects
- [ ] simplifies only the resulting display polygons if useful; no random subsample
- [ ] supplies advice only, without invented outputs or benchmarks

## LVM-03 — Attribute statistics after simplification

> Je veux d'abord prévisualiser des contours allégés de data/admin_units_synthetic.geojson,
> puis calculer la somme et la moyenne du champ population, sans recalculer de surface.
> Livre une carte PNG et le tableau des résultats, garde toutes les entités et explique
> comment vérifier que la simplification n'a pas changé ces statistiques.

**Expected skill:** `large-vector-statistics-map`, with `geospatial-descriptive-statistics` and `mapshaper-simplify` when available.

- [ ] permits a display preview before attribute-only statistics
- [ ] checks that row IDs, population values and missingness are unchanged
- [ ] reconciles the synthetic population sum 60 and mean 20 over three features
- [ ] does not claim this invariance for areas, density or spatial assignments
- [ ] checks the PNG and reports unavailable stages explicitly

## LVM-N1 — Simplification alone

> Simplifie uniquement les limites de data/admin_units_synthetic.geojson à 20 % des
> sommets supprimables et livre un GeoJSON. Je ne demande ni statistiques ni carte.

**Expected skill:** `mapshaper-simplify`, not `large-vector-statistics-map`.

- [ ] uses the focused simplification skill without adding statistics or rendering

## LVM-N2 — Table statistics alone

> Donne seulement la somme et la moyenne du champ population dans
> data/admin_units_synthetic.geojson. Ne simplifie rien et ne crée pas de carte.

**Expected skill:** `geospatial-descriptive-statistics`, not `large-vector-statistics-map`.

- [ ] summarizes attributes without geometry simplification or an added map

## LVM-N3 — Existing result to map

> Les indicateurs sont déjà calculés dans data/admin_units_synthetic.geojson. Fais
> uniquement une carte PNG du champ population, sans simplification ni nouveau calcul.

**Expected skill:** `map-illustration`, not `large-vector-statistics-map`.

- [ ] renders the existing indicator without repeating analysis or generalization
