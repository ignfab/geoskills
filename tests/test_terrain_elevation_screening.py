"""Run the documented terrain workflow against independent synthetic geometry/value oracles."""
from collections import Counter
import json
import os
import shutil
import subprocess
import unittest

from skill_examples import read_example
from test_workflows import DATA, GDALCase

REFERENCE = "terrain-elevation-screening/references/local-processing.md"


class TerrainScreeningTests(GDALCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        missing = [name for name in ("gdal_calc.py", "gdal_polygonize.py", "ogrinfo")
                   if not shutil.which(name)]
        if missing:
            message = "Missing GDAL Python utilities: " + ", ".join(missing)
            if os.environ.get("GEOSKILLS_REQUIRE_GDAL") == "1":
                raise RuntimeError(message)
            raise unittest.SkipTest(message)

    def prepare(self, rows=None, aoi=None, corner=None):
        source = DATA / "terrain_screening.asc"
        if rows is not None or corner is not None:
            lines = source.read_text().splitlines()
            if corner is not None:  # move the lower-left corner; cells stay 10 m
                lines[2:4] = [f"xllcorner {corner[0]}", f"yllcorner {corner[1]}"]
            if rows is not None:
                lines[6:] = [" ".join(map(str, row)) for row in rows]
            source = self.output / "source.asc"
            source.write_text("\n".join(lines) + "\n")
        # Assignment is authorized by the fixture metadata, not guessed from its location.
        self.run_tool("gdal_translate", "-a_srs", "EPSG:2154", "-ot", "Float32",
                      source, "dem_metric.tif")
        boundary = DATA / "terrain_screening_aoi.geojson"
        if aoi is not None:
            boundary = self.output / "aoi.geojson"
            boundary.write_text(json.dumps(aoi))
        self.run_tool("ogr2ogr", "aoi_metric.gpkg", boundary, "-nln", "aoi")
        self.env.update(RES_M="10", Z_MIN_M="0", Z_MAX_M="100",
                        SLOPE_MAX_DEG="5", MIN_AREA_M2="0")

    def recipe(self, heading):
        self.run_tool("bash", "-eu", "-c", read_example(REFERENCE, heading, language="bash"))

    def screen(self, slope=False):
        self.recipe("## Clip elevations")
        self.recipe("## Optional slope mask" if slope else "## Altitude-only mask")
        self.recipe("## Candidate polygons")

    def cells(self, name):
        """(x, y, value) of each cell centre, row by row from the top."""
        xyz = self.run_tool("gdal_translate", "-of", "XYZ", name, "/vsistdout/")
        return [tuple(map(float, line.split())) for line in xyz.splitlines()]

    def values(self, name):
        return [value for _, _, value in self.cells(name)]

    def candidates(self):
        # GeoJSON here retains projected coordinates; no RFC 7946 transformation requested.
        return json.loads(self.run_tool("ogr2ogr", "-f", "GeoJSON", "/vsistdout/",
                                        "candidates.gpkg"))["features"]

    def check_grids(self, epsg=2154):
        dem = json.loads(self.run_tool("gdalinfo", "-json", "elevation.tif"))
        mask = json.loads(self.run_tool("gdalinfo", "-json", "selection.tif"))
        self.assertEqual(dem["size"], mask["size"])
        self.assertEqual(dem["geoTransform"], mask["geoTransform"])
        self.assertEqual(mask["bands"][0]["noDataValue"], 255)
        for path in ("elevation.tif", "selection.tif", "candidates.gpkg"):
            self.assert_crs(path, epsg)

    def test_utm_analysis_grid_is_preserved(self):
        self.prepare()
        self.run_tool('gdalwarp', '-t_srs', 'EPSG:32631', '-tr', '10', '10', '-tap',
                      '-r', 'near', '-dstnodata', '-9999', 'dem_metric.tif', 'dem_utm.tif')
        self.run_tool('ogr2ogr', '-t_srs', 'EPSG:32631', 'aoi_utm.gpkg', 'aoi_metric.gpkg', '-nln', 'aoi')
        (self.output/'dem_utm.tif').replace(self.output/'dem_metric.tif')
        (self.output/'aoi_utm.gpkg').replace(self.output/'aoi_metric.gpkg')
        self.screen()
        self.check_grids(32631)
        selected = Counter(self.values('selection.tif'))[1]
        self.assertGreater(selected, 0)
        area = sum(feature['properties']['area_m2'] for feature in self.candidates())
        self.assertGreater(area, 0)
        self.assertLessEqual(area, selected * 100 + 1e-6)

    def test_inclusive_altitude_keeps_zero_and_preserves_missing_values_and_sources(self):
        sources = [DATA / "terrain_screening.asc", DATA / "terrain_screening_aoi.geojson"]
        before = {path: path.read_bytes() for path in sources}
        self.prepare()
        self.screen()
        self.assertEqual(Counter(self.values("selection.tif")), {1: 27, 0: 21, 255: 1})
        self.assertEqual(self.values("selection.tif")[0], 1)
        features = self.candidates()
        self.assertEqual(len(features), 1)
        self.assertAlmostEqual(features[0]["properties"]["area_m2"], 2700)
        self.check_grids()
        self.assertEqual(before, {path: path.read_bytes() for path in sources})
        self.assertFalse((DATA / "terrain_screening.asc.aux.xml").exists())

    def test_slope_excludes_steps_and_unknown_neighbourhoods(self):
        self.prepare()
        self.env["MIN_AREA_M2"] = "500"
        self.screen(slope=True)
        self.assertEqual(Counter(self.values("selection.tif")), {1: 8, 0: 16, 255: 25})
        features = self.candidates()
        self.assertEqual(len(features), 1)
        self.assertAlmostEqual(features[0]["properties"]["area_m2"], 800)
        # Horn slope on the 100 m step across 10 m cells: atan(5), in degrees.
        self.assertAlmostEqual(self.values("slope.tif")[3 * 7 + 3], 78.69007, places=4)
        self.assertEqual(self.values("slope.tif")[5 * 7 + 1], -9999)
        self.check_grids()

    def prepare_half_cell_shift(self):
        # ASC tiles often have corners offset by half a cell, and extracts start where their
        # request did: move the fixture and its AOI 5 m west and south, off the 10 m multiples.
        aoi = json.loads((DATA / "terrain_screening_aoi.geojson").read_text())
        geometry = aoi["features"][0]["geometry"]
        geometry["coordinates"] = [[[x - 5, y - 5] for x, y in ring]
                                   for ring in geometry["coordinates"]]
        self.prepare(aoi=aoi, corner=(649995, 6859995))

    def bounds(self, feature):
        xs, ys = zip(*feature["geometry"]["coordinates"][0])
        return min(xs), min(ys), max(xs), max(ys)

    def run_clip(self, prefix="", env=None):
        code = prefix + read_example(REFERENCE, "## Clip elevations", language="bash")
        return subprocess.run(["bash", "-eu", "-c", code], capture_output=True, text=True,
                              env=self.env if env is None else env, cwd=self.output, timeout=60)

    def test_clip_reads_a_shell_variable_that_is_not_exported(self):
        self.prepare()
        env = {key: value for key, value in self.env.items() if key != "RES_M"}
        result = self.run_clip("RES_M=10\n", env)
        self.assertEqual(result.returncode, 0, result.stderr)
        info = json.loads(self.run_tool("gdalinfo", "-json", "elevation.tif"))
        self.assertEqual(info["size"], [7, 7])

    def test_aoi_in_another_crs_stops_the_clip(self):
        # The window comes from the AOI extent read in the DEM's CRS: an AOI left in
        # EPSG:4326 must stop the recipe, not produce an empty or misplaced clip.
        self.prepare()
        self.run_tool("ogr2ogr", "-t_srs", "EPSG:4326", "-nln", "aoi", "aoi_wgs84.gpkg",
                      "aoi_metric.gpkg", "aoi")
        os.replace(self.output / "aoi_wgs84.gpkg", self.output / "aoi_metric.gpkg")
        result = self.run_clip()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("does not overlap dem_metric.tif", result.stderr)
        self.assertFalse((self.output / "elevation.tif").exists())

    def test_half_cell_origin_keeps_each_value_at_its_coordinates(self):
        self.prepare_half_cell_shift()
        self.screen()
        info = json.loads(self.run_tool("gdalinfo", "-json", "elevation.tif"))
        self.assertEqual((info["geoTransform"], info["size"]),
                         ([649995, 10, 0, 6860065, 0, -10], [7, 7]))
        # Every source cell, no row or column lost, at its own centre: x = 650000 + 10 * col.
        rows = (DATA / "terrain_screening.asc").read_text().splitlines()[6:]
        self.assertEqual(self.cells("elevation.tif"),
                         [(650000 + 10 * col, 6860060 - 10 * row, float(value))
                          for row, line in enumerate(rows)
                          for col, value in enumerate(line.split())])
        self.assertEqual(Counter(self.values("selection.tif")), {1: 27, 0: 21, 255: 1})
        feature, = self.candidates()
        self.assertAlmostEqual(feature["properties"]["area_m2"], 2700)
        # The 100 -> 200 m step stays at x = 650035, the source cell boundary.
        self.assertEqual(self.bounds(feature), (649995, 6859995, 650035, 6860065))
        self.check_grids()

    def test_half_cell_origin_moves_the_slope_screen_by_the_same_half_cell(self):
        self.prepare_half_cell_shift()
        self.env["MIN_AREA_M2"] = "500"
        self.screen(slope=True)
        self.assertEqual(Counter(self.values("selection.tif")), {1: 8, 0: 16, 255: 25})
        feature, = self.candidates()
        self.assertAlmostEqual(feature["properties"]["area_m2"], 800)
        # Unshifted, the candidate spans 650010-650030 x 6860010-6860060.
        self.assertEqual(self.bounds(feature), (650005, 6860005, 650025, 6860055))
        x, y, slope = self.cells("slope.tif")[3 * 7 + 3]
        self.assertEqual((x, y), (650030, 6860030))
        self.assertAlmostEqual(slope, 78.69007, places=4)
        self.check_grids()

    def test_empty_selection_retains_output_schema_and_crs(self):
        self.prepare()
        self.env.update(Z_MIN_M="300", Z_MAX_M="400")
        self.screen()
        self.assertEqual(Counter(self.values("selection.tif")), {0: 48, 255: 1})
        self.assertEqual(self.candidates(), [])
        self.assertIn("area_m2", self.run_tool("ogrinfo", "-so", "-al", "candidates.gpkg"))
        self.check_grids()

    def test_all_nodata_is_unknown_not_rejected(self):
        self.prepare([[-9999] * 7 for _ in range(7)])
        self.screen()
        self.assertEqual(Counter(self.values("selection.tif")), {255: 49})
        self.assertEqual(self.candidates(), [])
        self.check_grids()

    def test_negative_elevations_and_hole_are_preserved(self):
        rows = [[-5] * 7 for _ in range(7)]
        rows[3][3] = -9999
        self.prepare(rows)
        self.env.update(Z_MIN_M="-5", Z_MAX_M="0")
        self.screen()
        self.assertEqual(Counter(self.values("selection.tif")), {1: 48, 255: 1})
        feature, = self.candidates()
        self.assertEqual(feature["properties"]["area_m2"], 4800)
        self.assertEqual(len(feature["geometry"]["coordinates"]), 2)  # outer ring and hole

    def test_diagonal_cells_do_not_combine_to_meet_minimum_area(self):
        rows = [[200] * 7 for _ in range(7)]
        rows[2][2] = rows[3][3] = 100
        self.prepare(rows)
        self.env["MIN_AREA_M2"] = "150"
        self.screen()
        self.assertEqual(Counter(self.values("selection.tif")), {1: 2, 0: 47})
        self.assertEqual(self.candidates(), [])  # each separate 100 m² component is too small

    def test_exact_aoi_clipping_precedes_area_filter(self):
        aoi = json.loads((DATA / "terrain_screening_aoi.geojson").read_text())
        aoi["features"][0]["geometry"]["coordinates"] = [[
            [650003, 6860003], [650037, 6860003], [650037, 6860067],
            [650003, 6860067], [650003, 6860003]]]
        self.prepare([[100] * 7 for _ in range(7)], aoi=aoi)
        self.env["MIN_AREA_M2"] = "2200"
        self.screen()
        self.assertEqual(Counter(self.values("selection.tif")), {1: 28})
        # Selected pixel footprints cover 2800 m², but the exact AOI is only 34 * 64 = 2176.
        self.assertEqual(self.candidates(), [])


if __name__ == "__main__":
    unittest.main()
