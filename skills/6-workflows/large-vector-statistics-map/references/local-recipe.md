# Local recipe and stage handoffs

Use this recipe after metadata inspection and source filtering have produced a polygon
subset that fits memory. It is not a streaming reader. For huge files, use
`gdal-vector-processing` to filter by inspected layer/field names before this recipe;
use `spatial-aggregation` first if the result must have fewer zones than input objects.
For existing attributes alone, `geospatial-descriptive-statistics` can read a table
without any geometry. Never approximate the study population with a display sample.

The example uses the discovered string key `unit_id` and a numeric `population` count,
with no missing population values, to compute people per km². Replace those field names
and semantics for real inputs. Unknown units or denominators must be resolved before
density is calculated; do not invent them from the field name. The source may use any
known CRS, and `analysis_crs` accepts an EPSG string or a WKT definition. Choose a
suitable projected CRS with known linear units and area of use. EPSG:2154 is one option
only for suitable mainland-France inputs.

Create an unused working directory. In the Python snippets, `source` is the path to the
bounded input, `layer` its discovered layer name (or `None` for single-layer GeoJSON),
`out` a `pathlib.Path` to that directory, and `analysis_crs` the chosen definition.
Run without Python's `-O`: assertions below are deliberate validation gates.

## Prepare reference statistics

```python
import geopandas as gpd
import numpy as np
import pandas as pd
from pyproj import CRS

original = gpd.read_file(source, layer=layer)
assert len(original) and original.crs is not None
ids = original["unit_id"]
assert ids.notna().all() and ids.is_unique
assert ids.map(lambda value: isinstance(value, str)).all(), "Preserve source string IDs"
assert original.geom_type.isin(["Polygon", "MultiPolygon"]).all()
assert original.geometry.notna().all() and not original.geometry.is_empty.any()
assert original.geometry.is_valid.all(), "Audit geometry before measurement"
crs = CRS.from_user_input(analysis_crs)
assert crs.is_projected and len(crs.axis_info) >= 2
factors = [axis.unit_conversion_factor for axis in crs.axis_info[:2]]
assert all(np.isfinite(v) and v > 0 for v in factors)
assert np.isclose(factors[0], factors[1]), "Both horizontal axes need compatible units"
metric = original.to_crs(crs)
area_km2 = metric.area * factors[0] ** 2 / 1_000_000
population = pd.to_numeric(original["population"], errors="raise")
assert np.isfinite(population).all() and (population >= 0).all()
assert np.isfinite(area_km2).all() and (area_km2 > 0).all()
stats = pd.DataFrame({"unit_id": ids, "population": population,
                      "reference_area_km2": area_km2,
                      "people_per_km2": population / area_km2})
stats.to_csv(out / "statistics.csv", index=False)
original[["unit_id", original.geometry.name]].to_crs(4326).to_file(
    out / "display-input.geojson", driver="GeoJSON")
```

The sum of population is valid only when rows represent distinct populations. Overlapping
zones can double-count people. Do not sum densities or take their unweighted mean to
describe the whole territory. Record total/valid/missing counts; this small example stops
on missing counts rather than substituting zero. Add the explicit missing-value policy
required by the actual study instead of silently changing it.

## Simplify the display input

In that working directory, run:

```bash
mapshaper display-input.geojson \
  -simplify 20% weighted keep-shapes \
  -proj wgs84 -o format=geojson display-simplified.geojson
```

Reopen the result; compare validity, shared borders, parts, holes, area and displacement
against reference geometry. Measure actual bytes and vertices, not an expected 80%
file-size reduction. For a distance-based criterion use `mapshaper-simplify` with
Douglas-Peucker and a suitable projected CRS/tolerance. Do not add snapping or cleaning
to hide a failed geometry check. Keep the source and reference statistics intact.

## Join reference values to display geometry

```python
display = gpd.read_file(out / "display-simplified.geojson")
stats = pd.read_csv(out / "statistics.csv", dtype={"unit_id": str}, keep_default_na=False)
assert display.crs is not None and display.crs.to_epsg() == 4326
assert len(display) and display["unit_id"].notna().all() and display["unit_id"].is_unique
assert stats["unit_id"].notna().all() and stats["unit_id"].is_unique
assert set(display["unit_id"]) == set(stats["unit_id"]), "Missing or extra display IDs"
assert display.geometry.notna().all() and not display.geometry.is_empty.any()
assert display.geometry.is_valid.all()
assert display.geom_type.isin(["Polygon", "MultiPolygon"]).all()
mapped = display.merge(stats, on="unit_id", how="left", validate="one_to_one")
mapped.to_file(out / "map.geojson", driver="GeoJSON")
reopened = gpd.read_file(out / "map.geojson").set_index("unit_id").sort_index()
expected = stats.set_index("unit_id").sort_index()
assert reopened.crs.to_epsg() == 4326 and len(reopened) == len(expected)
pd.testing.assert_frame_equal(reopened[expected.columns], expected, check_dtype=False,
                              check_exact=False, rtol=1e-12, atol=1e-12)
```

The CSV is the statistical deliverable. `map.geojson` holds display geometry plus the
same indicators; its `reference_area_km2` deliberately describes the reference geometry,
not the displayed outline. Never recompute density from the simplified polygon's area.
Record the source date, analysis CRS/units, filters and field meanings in the report.

## Render and inspect

If `map-illustration` is available, use its renderer with the selected column and units.
Otherwise this minimal static route needs only the vector packages above and Matplotlib:

```python
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

fig, ax = plt.subplots(figsize=(10, 7))
mapped.to_crs(analysis_crs).plot(
    ax=ax, column="people_per_km2", cmap="YlOrRd", legend=True,
    legend_kwds={"label": "People per km² (reference areas)"},
    edgecolor="#444444", linewidth=0.4,
    missing_kwds={"color": "lightgrey", "label": "No data"})
ax.set_title("Population density — simplified display boundaries")
ax.set_axis_off()
fig.text(0.02, 0.02, "Source: supplied data; edition unknown", fontsize=9)
fig.tight_layout(rect=(0, 0.05, 1, 1))
fig.savefig(out / "map.png", dpi=150)
plt.close(fig)
```

Replace the title and source note with verified metadata. Inspect the actual PNG at its
delivery size: extent, small islands, plausible indicator range, readable legend/title
and no clipped text. If small parts vanish at that scale, add an inset or change the
extent; keeping them in the data is not sufficient. Report file bytes and dimensions.
HTML needs `map-illustration`'s browser checks and resource disclosure, not just a valid
GeoJSON. Record any unperformed geometry or rendering checks explicitly.
