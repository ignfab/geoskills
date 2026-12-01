"""Exercise documented statistical/display handoffs; no large-data benchmark."""
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from skill_examples import read_example, run_example

REFERENCE = "large-vector-statistics-map/references/local-recipe.md"
FIXTURE = Path(__file__).parent / "data" / "admin_units_synthetic.geojson"


class LargeVectorStatisticsMapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        missing = [name for name in ("geopandas", "shapely", "matplotlib")
                   if importlib.util.find_spec(name) is None]
        if missing:
            raise unittest.SkipTest("Missing local recipe dependencies: " + ", ".join(missing))

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="geoskills-vector-map-")
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name)
        self.source_bytes = FIXTURE.read_bytes()
        self.ns = {"source": FIXTURE, "layer": None, "out": self.out, "analysis_crs": "EPSG:2154"}

    def tearDown(self):
        self.assertEqual(FIXTURE.read_bytes(), self.source_bytes)

    def prepare(self):
        run_example(REFERENCE, "## Prepare reference statistics", self.ns)

    def controlled_display(self):
        """A deliberately smaller outline tests that the join never recomputes density.

        This fixture exercises the handoff only; it is not a Mapshaper simulation.
        """
        from shapely.affinity import scale
        display = self.ns["original"][["unit_id", "geometry"]].iloc[::-1].copy()
        display.geometry = display.geometry.map(lambda geom: scale(geom, xfact=0.5, yfact=0.5))
        return display

    def join(self, display):
        display.to_file(self.out / "display-simplified.geojson", driver="GeoJSON")
        run_example(REFERENCE, "## Join reference values to display geometry", self.ns)

    def test_reference_measures_survive_reordered_changed_geometry_and_render(self):
        from PIL import Image
        from pyproj import Geod
        self.prepare()
        original, stats = self.ns["original"], self.ns["stats"]
        self.assertEqual(stats.unit_id.tolist(), ["001", "002", "003"])
        self.assertEqual(stats.population.sum(), 60)
        self.assertEqual(stats.population.mean(), 20)
        # Independent ellipsoidal area oracle: small mainland-France polygons.
        geod = Geod(ellps="GRS80")
        for geom, area in zip(original.geometry, stats.reference_area_km2):
            oracle = abs(geod.geometry_area_perimeter(geom)[0]) / 1_000_000
            self.assertAlmostEqual(area / oracle, 1, delta=0.005)
        self.join(self.controlled_display())
        mapped = self.ns["mapped"].set_index("unit_id")
        expected = stats.set_index("unit_id")
        for key in expected.index:
            self.assertAlmostEqual(mapped.loc[key, "people_per_km2"],
                                   expected.loc[key, "people_per_km2"])
        display_area = mapped.to_crs(2154).area / 1_000_000
        self.assertTrue((display_area < mapped.reference_area_km2 * 0.3).all())
        run_example(REFERENCE, "## Render and inspect", self.ns)
        with Image.open(self.out / "map.png") as image:
            self.assertEqual(image.size, (1500, 1050))
            self.assertIsNotNone(image.convert("RGB").getbbox())
        # Human visual QA remains distinct from these artifact checks.

    def test_missing_or_duplicate_ids_stop_join(self):
        self.prepare()
        display = self.controlled_display()
        with self.assertRaisesRegex(AssertionError, "Missing or extra display IDs"):
            self.join(display.iloc[:2])
        display.loc[display.index[0], "unit_id"] = display.iloc[1].unit_id
        with self.assertRaises(AssertionError):
            self.join(display)

    def test_custom_wkt_with_feet_preserves_square_kilometres(self):
        from pyproj import CRS
        self.prepare()
        expected = self.ns["stats"].reference_area_km2.copy()
        self.ns["analysis_crs"] = CRS.from_proj4(
            "+proj=lcc +lat_1=49 +lat_2=44 +lat_0=46.5 +lon_0=3 "
            "+x_0=700000 +y_0=6600000 +ellps=GRS80 +units=ft +no_defs"
        ).to_wkt()
        self.ns["out"] = self.out / "feet"
        self.ns["out"].mkdir()
        self.prepare()
        for actual, wanted in zip(self.ns["stats"].reference_area_km2, expected):
            self.assertAlmostEqual(actual, wanted, places=8)

    def test_mapshaper_simplification_keeps_reference_indicators(self):
        if not shutil.which("mapshaper"):
            if os.environ.get("GEOSKILLS_REQUIRE_MAPSHAPER") == "1":
                self.fail("Missing Mapshaper test dependencies: mapshaper")
            self.skipTest("Missing Mapshaper test dependencies: mapshaper")
        from shapely import get_num_coordinates
        self.prepare()
        recipe = read_example(REFERENCE, "## Simplify the display input", language="bash")
        subprocess.run(["bash", "-eu", "-c", recipe], cwd=self.out,
                       check=True, capture_output=True, text=True, timeout=60)
        run_example(REFERENCE, "## Join reference values to display geometry", self.ns)
        original, mapped = self.ns["original"], self.ns["mapped"]
        self.assertEqual(len(mapped), len(original))
        self.assertLess(get_num_coordinates(mapped.geometry).sum(),
                        get_num_coordinates(original.geometry).sum())
        self.assertEqual(mapped.population.sum(), 60)


if __name__ == "__main__":
    unittest.main()
