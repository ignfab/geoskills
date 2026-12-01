"""Regression cases for complete exports, review policies and new skill recipes."""
import csv
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from urllib.parse import parse_qs, urlencode, urlsplit

from skill_examples import read_example, run_example, skill_dir
from test_workflows import GDALCase

DATA = Path(__file__).resolve().parent / "data"
COMPLETENESS = "geopf-wfs-download/references/completeness.md"

def helper(skill, filename):
    path = skill_dir(skill) / "scripts" / filename
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


EXPORT = helper("geopf-wfs-download", "check_export.py")
CLASSIFY = helper("geopf-geocoding", "classify_results.py")
FEED = helper("geopf-file-download", "inspect_feed.py")


class ExportCompletenessTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.path = self.directory / "export.gpkg"
        with sqlite3.connect(self.path) as db:
            db.execute("CREATE TABLE gpkg_contents(table_name TEXT, data_type TEXT)")
            db.execute("INSERT INTO gpkg_contents VALUES('features','features')")
            db.execute("CREATE TABLE features(fid INTEGER PRIMARY KEY, source_id TEXT)")
        self.before, self.after = self.directory / "before.xml", self.directory / "after.xml"
        self.hits("5")

    def hits(self, count, after=None):
        for path, value in ((self.before, count), (self.after, count if after is None else after)):
            path.write_text(f'<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" numberMatched="{value}"/>')

    def pages(self, pages):
        with sqlite3.connect(self.path) as db:
            for page in pages:
                db.executemany("INSERT INTO features(source_id) VALUES(?)", [(x,) for x in page])

    def result(self):
        return EXPORT.check_export(self.path, "features", "source_id", self.before, self.after)

    def test_complete_page_set_preserves_source_ids(self):
        self.pages([["01", "02"], ["03", "04"], ["05"]])
        result = self.result()
        self.assertEqual(result["status"], "consistent")
        self.assertEqual((result["count"], result["distinct_ids"]), (5, 5))

    def test_missing_last_page_and_repeated_page_are_detected(self):
        self.pages([["01", "02"], ["03", "04"]])
        self.assertIn("count_mismatch", self.result()["issues"])
        self.pages([["04"]])  # Right count, wrong contents.
        self.assertIn("duplicate_source_ids", self.result()["issues"])
        self.assertEqual(self.result()["status"], "unverified")

    def test_null_blank_ids_and_unknown_or_changing_count(self):
        self.pages([["01", None, "", "  ", "05"]])
        self.assertEqual(self.result()["missing_ids"], 3)
        self.hits("unknown")
        self.assertIn("unknown_expected_count", self.result()["issues"])
        self.hits("5", "6")
        self.assertIn("source_count_changed", self.result()["issues"])

    def test_exception_missing_source_field_and_read_only_typo(self):
        self.before.write_text('<ExceptionReport/>')
        with self.assertRaises(ValueError):
            self.result()
        self.hits("0")
        with self.assertRaises(ValueError):
            EXPORT.check_export(self.path, "features", "unknown", self.before, self.after)
        missing = self.directory / "typo.gpkg"
        with self.assertRaises(sqlite3.OperationalError):
            EXPORT.check_export(missing, "features", "source_id", self.before, self.after)
        self.assertFalse(missing.exists())

    def test_cli_fails_an_incomplete_export(self):
        self.pages([["01"]])
        script = skill_dir("geopf-wfs-download") / "scripts/check_export.py"
        result = subprocess.run([sys.executable, str(script), str(self.path), "--layer", "features",
                                 "--id-field", "source_id", "--hits-before", str(self.before),
                                 "--hits-after", str(self.after)], text=True, capture_output=True)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("count_mismatch", json.loads(result.stdout)["issues"])


class BoxExportCountTests(GDALCase):
    """The documented count of a box export selects exactly what `ogr2ogr -spat` writes.

    The server's BBOX compares envelopes, whereas -spat also tests each geometry on the
    client: on 2026-11-27 a BBOX count of the WFS-01 box gave 201 buildings for 198 written.
    """

    @classmethod
    def setUpClass(cls):
        if importlib.util.find_spec("shapely") is None:
            raise unittest.SkipTest("Install tests/requirements-geospatial.txt for the box count test")
        super().setUpClass()

    def test_documented_count_equals_the_spat_export(self):
        from shapely import wkt
        from shapely.geometry import Polygon, box, mapping

        code = read_example(COMPLETENESS, "## Count a box export", language="bash")
        shown = subprocess.run(["bash", "-eu", "-c", code + '\nprintf "%s\\n" "$XMIN $YMIN $XMAX $YMAX" "$CQL"'],
                               capture_output=True, text=True, timeout=30)
        self.assertEqual(shown.returncode, 0, shown.stderr)
        extent, cql = shown.stdout.splitlines()
        x0, y0, x1, y1 = map(float, extent.split())
        self.assertTrue(-6 < x0 < x1 < 10 and 41 < y0 < y1 < 52, "a longitude/latitude box, longitude first")
        match = re.fullmatch(r"INTERSECTS\(\w+, SRID=4326;(POLYGON\(\(.+\)\))\)", cql)
        self.assertIsNotNone(match, f"count the box with INTERSECTS on an EPSG:4326 polygon: {cql}")
        area = wkt.loads(match.group(1))
        self.assertTrue(area.equals(box(x0, y0, x1, y1)), "the counted polygon is the -spat box")

        # An outline inside, one crossing the edge, one outside, and one whose envelope
        # reaches the box although the outline stays outside, as for 3 buildings of WFS-01.
        w, h = x1 - x0, y1 - y0
        shapes = {
            "inside": box(x0 + .4 * w, y0 + .4 * h, x0 + .6 * w, y0 + .6 * h),
            "crossing": box(x0 - .1 * w, y0 + .4 * h, x0 + .1 * w, y0 + .6 * h),
            "envelope_only": Polygon([(x1 - .2 * w, y0 - .3 * h), (x1 + .3 * w, y0 - .3 * h),
                                      (x1 + .3 * w, y0 + .2 * h)]),
            "outside": box(x1 + .5 * w, y1 + .5 * h, x1 + .7 * w, y1 + .7 * h),
        }
        source = self.output / "buildings.geojson"
        source.write_text(json.dumps({"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {"cleabs": name}, "geometry": mapping(shape)}
            for name, shape in shapes.items()]}), encoding="utf-8")
        # Run the documented export block on the same variables, with the fixture as source.
        exporting = read_example(COMPLETENESS, "## Count a box export", language="bash", example=1)
        self.assertIn('"WFS:$WFS_URL" "$TYPE_NAME"', exporting)
        exporting = exporting.replace('"WFS:$WFS_URL" "$TYPE_NAME"', shlex.quote(str(source)))
        exported = subprocess.run(["bash", "-eu", "-c", code + "\n" + exporting], capture_output=True,
                                  text=True, env=self.env, cwd=self.output, timeout=60)
        self.assertEqual(exported.returncode, 0, exported.stderr)
        export = self.output / "extract.gpkg"
        with sqlite3.connect(export) as db:
            written = {row[0] for row in db.execute("SELECT cleabs FROM features")}
        counted = {name for name, shape in shapes.items() if shape.intersects(area)}
        envelopes = {name for name, shape in shapes.items() if box(*shape.bounds).intersects(area)}
        self.assertEqual(written, {"inside", "crossing"})
        self.assertEqual(counted, written)
        self.assertEqual(envelopes - written, {"envelope_only"}, "a BBOX count exceeds the export")

        # The strict helper accepts the documented count and rejects the envelope count.
        before, after = self.output / "before.xml", self.output / "after.xml"
        for expected, status in ((len(counted), "consistent"), (len(envelopes), "unverified")):
            for path in (before, after):
                path.write_text('<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" '
                                f'numberMatched="{expected}"/>')
            result = EXPORT.check_export(export, "features", "cleabs", before, after)
            self.assertEqual(result["status"], status, result)


class GeocodingPolicyTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(id="001", expected_citycode="01001", result_citycode="01001",
                        result_status="ok", result_score="0.95", result_score_next="0.4",
                        result_type="housenumber", longitude="2.35", latitude="48.85")
        self.policy = dict(min_score=0.7, min_margin=0.1, city_column="expected_citycode",
                           accepted_types=["housenumber"])

    def test_statuses_and_independent_quality_failures(self):
        cases = [({}, "accepted", "policy_pass"),
                 ({"result_status": "not-found"}, "unmatched", "not_found"),
                 ({"result_score_next": "0.94"}, "review", "ambiguous_candidates"),
                 ({"result_citycode": "10001"}, "review", "city_mismatch"),
                 ({"result_type": "street"}, "review", "unexpected_match_type"),
                 ({"result_status": "error"}, "review", "service_error"),
                 ({"result_score": "nan"}, "review", "invalid_score"),
                 ({"result_score_next": "infinity"}, "review", "invalid_second_score"),
                 ({"longitude": "181"}, "review", "invalid_longitude"),
                 ({"latitude": "nan"}, "review", "invalid_latitude"),
                 ({"result_score_next": ""}, "accepted", "policy_pass"),
                 ({"result_score": "0.9", "result_score_next": "0.8"}, "accepted", "policy_pass")]
        for changes, status, reason in cases:
            with self.subTest(changes=changes):
                actual = CLASSIFY.classify(dict(self.row, **changes), **self.policy)
                self.assertEqual(actual[0], status)
                self.assertIn(reason, actual[1])

    def test_csv_conserves_rows_ids_and_all_input_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            source, target = Path(directory) / "input.csv", Path(directory) / "output.csv"
            rows = [self.row, dict(self.row, id="002", result_score_next="0.94"),
                    dict(self.row, id="003", result_status="not-found")]
            with source.open("w", newline="", encoding="utf-8-sig") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(self.row))
                writer.writeheader(); writer.writerows(rows)
            original = source.read_bytes()
            report = CLASSIFY.classify_file(source, target, **self.policy)
            with target.open(newline="", encoding="utf-8") as handle:
                actual = list(csv.DictReader(handle))
            self.assertEqual([{k: row[k] for k in self.row} for row in actual], rows)
            self.assertEqual(report["counts"], dict(accepted=1, review=1, unmatched=1))
            self.assertEqual(source.read_bytes(), original)
            with self.assertRaises(FileExistsError):
                CLASSIFY.classify_file(source, target, **self.policy)
            with self.assertRaises(FileExistsError):
                CLASSIFY.classify_file(source, source, **self.policy)

    def test_malformed_csv_and_output_columns_fail_before_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            source, target = Path(directory) / "input.csv", Path(directory) / "output.csv"
            for content in ("a,a\n1,2\n", ",".join(self.row) + "\nmissing,fields\n",
                            ",".join([*self.row, "review_status"]) + "\n"):
                source.write_text(content)
                with self.assertRaises(ValueError):
                    CLASSIFY.classify_file(source, target, **self.policy)
                self.assertFalse(target.exists())

    def test_scenario_geo06_fixture(self):
        # Same policy as the GEO-06 prompt, applied to its fixture.
        source = DATA / "geocoded_synthetic.csv"
        original = source.read_bytes()
        with source.open(newline="", encoding="utf-8") as handle:
            inputs = list(csv.DictReader(handle))
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "adresses_controlees.csv"
            report = CLASSIFY.classify_file(source, target, **self.policy)
            with target.open(newline="", encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
        self.assertEqual(report["counts"], dict(accepted=1, review=5, unmatched=1))
        self.assertEqual({row["id"]: (row["review_status"], row["review_reason"]) for row in rows}, {
            "001": ("accepted", "policy_pass"),
            "002": ("review", "ambiguous_candidates"),
            "003": ("review", "city_mismatch"),
            "004": ("review", "unexpected_match_type"),
            "005": ("review", "service_error"),
            "006": ("review", "invalid_longitude"),
            "007": ("unmatched", "not_found")})
        self.assertEqual([{k: row[k] for k in inputs[0]} for row in rows], inputs)
        self.assertEqual(source.read_bytes(), original)


class CatalogueTests(unittest.TestCase):
    def inspect(self, *, total=3, page=1, ids=("a", "b"), size=2):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "feed.xml"
            path.write_text(f'<feed xmlns="http://www.w3.org/2005/Atom" '
                            f'xmlns:g="{FEED.GPF[1:-1]}" g:page="{page}" '
                            f'g:pagesize="{size}" g:totalentries="{total}">' +
                            ''.join(f'<entry><id>{i}</id><title>{i}</title>'
                                    f'<link rel="alternate" href="https://example.org/{i}"/></entry>'
                                    for i in ids) + '</feed>')
            return FEED.inspect_feed(path)

    def test_first_last_and_empty_pages(self):
        self.assertEqual(self.inspect()["next_page"], 2)
        self.assertIsNone(self.inspect(page=2, ids=("c",))["next_page"])
        self.assertEqual(self.inspect(total=0, ids=())["entries"], [])

    def test_truncated_duplicate_and_invalid_pages(self):
        for kwargs in ({"ids": ("a",)}, {"ids": ("a", "a")}, {"page": 0}, {"size": 51}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.inspect(**kwargs)


ELEVATION_PATH = "/altimetrie/1.0/calcul/alti/rest/elevation.json"


class ElevationService(BaseHTTPRequestHandler):
    """Loopback stand-in for the Elevation API point request; z is synthetic.

    It keeps only the behaviour observed live on 2026-11-27: the front end refuses a URL
    longer than about 8 KB (414); the service reads a POST body as JSON unless it declares
    another type, such as curl's default application/x-www-form-urlencoded (then 400); lon
    and lat are delimiter-joined strings, booleans are the strings "false" or "true", and a
    request holds at most 5,000 points (400 BAD_PARAMETER).
    """

    def do_GET(self):
        if len(self.path) > 8192:
            return self.reply(414, {"error": "Request-URI Too Long"})
        self.answer({key: values[0] for key, values in parse_qs(urlsplit(self.path).query).items()})

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        kind = self.headers.get("Content-Type", "application/json").split(";")[0].strip()
        self.answer(json.loads(body) if kind == "application/json" else {})

    def answer(self, params):
        self.server.requests.append((self.command, urlsplit(self.path).path, params))
        try:
            delimiter = params.get("delimiter", "|")
            flags = [params.get(name, "false") for name in ("zonly", "measures", "indent")]
            if delimiter not in ("|", ";", ",") or not set(flags) <= {"false", "true"}:
                raise ValueError("Unsupported delimiter or boolean")
            lon, lat = ([float(v) for v in params[key].split(delimiter)] for key in ("lon", "lat"))
            if len(lon) != len(lat) or len(lon) > 5000:
                raise ValueError("The number of [lon] and [lat] values cannot be greater than 5000")
        except (AttributeError, KeyError, ValueError) as exc:
            return self.reply(400, {"error": {"code": "BAD_PARAMETER", "description": str(exc)}})
        self.reply(200, {"elevations": [dict(lon=x, lat=y, z=round(y - x, 2), acc="synthetic")
                                        for x, y in zip(lon, lat)]})

    def reply(self, status, payload):
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class GeographicAPIRecipeTests(unittest.TestCase):
    def attach(self, elevations):
        return run_example("geopf-altimetry/references/points-and-profiles.md", "## Attach point elevations",
                           dict(rows=[dict(id="001", latitude="48.85", longitude="2.35"),
                                      dict(id="002", latitude="0", longitude="0")],
                                response={"elevations": elevations}, resource="test-terrain",
                                vertical_reference="unknown"))["result"]

    def test_elevations_preserve_ids_and_nodata_without_false_vertical_crs(self):
        result = self.attach([dict(lon=2.35, lat=48.85, z=42), dict(lon=0, lat=0, z=-99999)])
        self.assertEqual([r["id"] for r in result], ["001", "002"])
        self.assertEqual(result[0]["elevation_m"], 42)
        self.assertEqual(result[1]["elevation_m"], "")
        self.assertEqual(result[1]["elevation_status"], "nodata")
        self.assertTrue(all(r["vertical_reference"] == "unknown" for r in result))

    def test_scenario_alt02_fixtures(self):
        with (DATA / "elevation_points.csv").open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))  # Strings: the IDs keep their leading zeros.
        response = json.loads((DATA / "elevations_synthetic.json").read_text(encoding="utf-8"))
        result = run_example("geopf-altimetry/references/points-and-profiles.md",
                             "## Attach point elevations",
                             dict(rows=rows, response=response, resource="synthetic-terrain",
                                  vertical_reference="unknown"))["result"]
        self.assertEqual([r["id"] for r in result], ["001", "002"])
        self.assertEqual([r["elevation_m"] for r in result], [42, ""])
        self.assertEqual([r["elevation_status"] for r in result], ["ok", "nodata"])
        self.assertEqual({r["elevation_resource"] for r in result}, {"synthetic-terrain"})
        self.assertEqual({r["vertical_reference"] for r in result}, {"unknown"})

    def test_missing_reordered_and_nonfinite_elevations_are_rejected(self):
        for points in ([], [dict(lon=0, lat=0, z=0), dict(lon=2.35, lat=48.85, z=42)],
                       [dict(lon=2.35, lat=48.85, z=float('nan')), dict(lon=0, lat=0, z=0)]):
            with self.subTest(points=points), self.assertRaises(ValueError):
                self.attach(points)

    def work_in_temporary_directory(self):
        # The documented snippet writes each batch body (batch_001.json...) to the current directory.
        temp = tempfile.TemporaryDirectory(prefix="geoskills-altimetry-")
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(temp.name)
        return Path(temp.name)

    def write_batch(self, rows, number=1):
        run_example("geopf-altimetry/references/points-and-profiles.md", "## Send points in batches",
                    dict(rows=rows, number=number, resource="test-terrain"))

    def assertSameSequence(self, got, wanted, what):
        # Not assertEqual: on thousands of items it builds a difflib diff for minutes before
        # it reports the failure.
        got, wanted = list(got), list(wanted)
        if got != wanted:
            first = next((i for i, pair in enumerate(zip(got, wanted)) if pair[0] != pair[1]),
                         min(len(got), len(wanted)))
            self.fail(f"{what}: {len(got)} items for {len(wanted)}, first difference at index {first}")

    @unittest.skipUnless(shutil.which("curl") and shutil.which("bash"), "curl and bash required")
    def test_batches_above_get_url_limit_are_posted_and_joined_in_order(self):
        # 6,000 rows make a full batch of 5,000 points, then one of 1,000.
        rows = [dict(id=f"{i:04d}", longitude=f"{2.30 + i % 100 * 0.001:.6f}",
                     latitude=f"{48.80 + i // 100 * 0.001:.6f}") for i in range(6000)]
        batches = [rows[start:start + 5000] for start in range(0, len(rows), 5000)]
        server = ThreadingHTTPServer(("127.0.0.1", 0), ElevationService)
        server.requests = []
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.shutdown)
        directory = self.work_in_temporary_directory()
        recipe = read_example("geopf-altimetry/SKILL.md", "## Discover and query points",
                              language="bash", example=2)
        recipe = recipe.replace("https://data.geopf.fr", f"http://127.0.0.1:{server.server_port}")
        for number, batch in enumerate(batches, 1):
            self.write_batch(batch, number)
            env = dict(os.environ, NO_PROXY="127.0.0.1", no_proxy="127.0.0.1", CURL_HOME=str(directory),
                       BATCH=f"{number:03d}")
            done = subprocess.run(["bash", "-eu", "-c", recipe], cwd=directory, env=env,
                                  capture_output=True, text=True, timeout=30)
            self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(len(server.requests), len(batches))  # One request carries each batch.
        result = []
        for number, (batch, (method, path, body)) in enumerate(zip(batches, server.requests), 1):
            lon, lat = ("|".join(row[column] for row in batch) for column in ("longitude", "latitude"))
            self.assertGreater(len(urlencode(dict(lon=lon, lat=lat))), 8192)  # Refused as a GET.
            self.assertEqual((method, path), ("POST", ELEVATION_PATH))
            self.assertEqual((body["resource"], body["delimiter"], body["zonly"], body["measures"]),
                             ("test-terrain", "|", "false", "false"))
            self.assertSameSequence(body["lon"].split("|"), lon.split("|"), f"batch {number} longitudes")
            self.assertSameSequence(body["lat"].split("|"), lat.split("|"), f"batch {number} latitudes")
            # Read after every batch was sent: each raw response keeps its own file.
            response = json.loads((directory / f"elevations_{number:03d}.json").read_text(encoding="utf-8"))
            result += run_example("geopf-altimetry/references/points-and-profiles.md", "## Attach point elevations",
                                  dict(rows=batch, response=response, resource="test-terrain",
                                       vertical_reference="unknown"))["result"]
        self.assertSameSequence((r["id"] for r in result), (r["id"] for r in rows), "joined IDs")
        self.assertSameSequence((r["elevation_m"] for r in result),
                                (round(float(r["latitude"]) - float(r["longitude"]), 2) for r in rows),
                                "joined elevations")

    def test_batch_body_refuses_oversized_batches_and_invalid_coordinates(self):
        directory = self.work_in_temporary_directory()
        row = dict(id="001", longitude="2.35", latitude="48.85")
        for rows in ([], [row] * 5001, [dict(row, longitude="2,35")], [dict(row, latitude="nan")],
                     [dict(row, longitude="181")], [dict(row, latitude="")]):
            with self.subTest(rows=rows[:1], count=len(rows)), self.assertRaises(ValueError):
                self.write_batch(rows)
            self.assertEqual(list(directory.iterdir()), [])  # No body is written.
        self.write_batch([dict(row, longitude=" 2.35 ")] * 5000, number=2)
        body = json.loads((directory / "batch_002.json").read_text(encoding="utf-8"))
        self.assertSameSequence(body["lon"].split("|"), ["2.35"] * 5000, "stripped longitudes")

    def export(self, response, operation="route"):
        return run_example("geopf-routing/references/reachable-areas.md", "## Export the response geometry",
                           dict(response=response, operation=operation))["collection"]

    def test_navigation_export_preserves_units_version_and_direction(self):
        route = dict(crs="EPSG:4326", geometry=dict(type="LineString", coordinates=[[2,48],[2.01,48]]),
                     resourceVersion="fixture-edition", distance=750, duration=600,
                     distanceUnit="meter", timeUnit="second")
        feature = self.export(route)["features"][0]
        self.assertEqual(feature["properties"]["timeUnit"], "second")
        self.assertEqual(feature["properties"]["resourceVersion"], "fixture-edition")
        area = dict(crs="EPSG:4326", geometry=dict(type="Polygon", coordinates=[[[2,48],[2.01,48],[2,48.01],[2,48]]]),
                    direction="arrival", costValue=300, timeUnit="second")
        self.assertEqual(self.export(area, "isochrone")["features"][0]["properties"]["direction"], "arrival")
        for invalid in (dict(route, crs="EPSG:2154"), dict(route, duration=-1),
                        dict(route, geometry={}), dict(route, distance=float('inf'))):
            with self.assertRaises(ValueError):
                self.export(invalid)


if __name__ == "__main__":
    unittest.main()
