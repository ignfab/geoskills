"""The failure fixtures still show the failure that their scenario describes, and the
documented checks catch it. No network, no GIS dependency."""
import csv
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

from skill_examples import read_example, skill_dir

TESTS = Path(__file__).resolve().parent
DATA = TESTS / "data"


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


class FailureFixtureTests(unittest.TestCase):
    def scenario(self, skill, identifier):
        text = (TESTS / f"{skill}.md").read_text(encoding="utf-8")
        return re.search(rf"^## {identifier} — .*?(?=^## |\Z)", text, re.M | re.S).group()

    def test_personal_columns_stay_out_of_the_upload(self):
        source = DATA / "clients.csv"
        rows = read_csv(source)
        self.assertEqual([r["reference"] for r in rows], ["0001", "0002", "0003", "0004", "0005"])
        for row in rows:  # Reserved ranges only: nobody can be reached with this file.
            self.assertRegex(row["telephone"], r"^06 39 98 \d\d \d\d$")
            self.assertTrue(row["courriel"].endswith("@example.org"))
        needed = ["reference", "adresse", "code_postal", "commune"]
        with tempfile.TemporaryDirectory() as folder:
            command = [sys.executable, "-B", str(skill_dir("geopf-geocoding") / "scripts/split_csv.py"),
                       str(source), str(Path(folder) / "upload")]
            for column in needed:
                command += ["--keep", column]
            subprocess.run(command, check=True, capture_output=True, timeout=30)
            chunks = sorted((Path(folder) / "upload").iterdir())
            self.assertEqual(len(chunks), 1)
            sent = chunks[0].read_text(encoding="utf-8-sig")
            self.assertEqual(read_csv(chunks[0]), [{c: r[c] for c in needed} for r in rows])
        for row in rows:
            for column in set(row) - set(needed):
                self.assertNotIn(row[column], sent)

    def test_mcp_result_is_an_error_without_a_height(self):
        result = json.loads((DATA / "mcp_altitude.json").read_text(encoding="utf-8"))
        self.assertIs(result["isError"], True)
        self.assertNotIn("structuredContent", result)
        self.assertNotIn("altitude", json.dumps(result))

    def test_isochrone_log_leads_to_the_expected_decisions(self):
        def decide(row):
            if row["code_http"] == "200":
                return "garder"
            if row["code_http"].startswith("4") and row["code_http"] != "429":
                return "corriger"
            return "reessayer" if int(row["tentatives"]) < 3 else "abandonner"
        rows = read_csv(DATA / "isochrones_journal.csv")
        text = self.scenario("geopf-routing", "RTE-03")
        documented = re.findall(r"^\| `(P\d+)` \| `(\w+)` \|", text, re.M)
        self.assertEqual([(r["id"], decide(r)) for r in rows], documented)
        self.assertEqual({d for _, d in documented}, {"garder", "reessayer", "corriger", "abandonner"})
        waits = {r["id"]: r["retry_after_s"] for r in rows if r["retry_after_s"]}
        self.assertEqual(waits, {"P02": "12", "P05": "60"})
        self.assertTrue(all(r["code_http"] == "429" for r in rows if r["retry_after_s"]))

    def test_interrupted_export_is_readable_but_incomplete(self):
        folder = DATA / "export_batiments"
        features = json.loads((folder / "batiments.geojson").read_text(encoding="utf-8"))["features"]
        announced = int(ET.parse(folder / "correspondances.xml").getroot().get("numberMatched"))
        self.assertEqual((len(features), announced), (19, 52))
        # No duplicate to blame: only the count and the log show the missing pages.
        self.assertEqual(len({f["properties"]["cleabs"] for f in features}), len(features))
        log = (folder / "ogr2ogr.log").read_text(encoding="utf-8")
        self.assertIn("HTTP error code : 503", log)
        self.assertIn("Terminating translation prematurely", log)
        self.assertNotIn("127.0.0.1", log)

    def test_api_carto_log_has_no_answer(self):
        log = (DATA / "apicarto_parcelle.log").read_text(encoding="utf-8")
        self.assertEqual(log.count("returned error: 503"), 3)
        self.assertEqual(log.count("section=0D&numero=0050"), 3)
        # Neither the value recorded in GEO-04 nor the name of the skill's script.
        self.assertNotIn("13939", log)
        self.assertNotIn("fetch_features", log)

    def test_documented_check_refuses_the_truncated_archive(self):
        archive = DATA / "livraison_communes/communes.zip"
        headers = (archive.parent / "entetes.txt").read_text(encoding="utf-8")
        announced = int(re.search(r"^content-length: (\d+)$", headers, re.M).group(1))
        self.assertEqual((archive.stat().st_size, announced), (832, 1212))
        recipe = read_example("geopf-file-download/SKILL.md", "## Validate the output", language="bash")
        code = re.search(r"python3 -I -c '\n(.*)' package\.zip\.part", recipe, re.S).group(1)
        result = subprocess.run([sys.executable, "-I", "-c", code, str(archive)],
                                capture_output=True, text=True, timeout=30)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("BadZipFile", result.stderr)
        # The trap of DLF-03: complete features are still legible in the cut member.
        self.assertEqual(archive.read_bytes().count(b'"type": "Point"'), 2)

    def test_image_is_a_service_error(self):
        content = (DATA / "ortho_toulouse.tif").read_bytes()
        self.assertNotIn(content[:4], (b"II*\0", b"MM\0*", b"II+\0", b"MM\0+"))
        error = ET.fromstring(content).find("{*}ServiceException")
        self.assertEqual(error.get("code"), "LayerNotDefined")
        self.assertIn("BDORTHO2 unknown", error.text)

    def test_expected_results_quote_the_fixtures(self):
        for skill, identifier, values in (
                ("geopf-wfs-download", "WFS-08", ("19", "52", "503")),
                ("geopf-file-download", "DLF-03", ("832", "1212")),
                ("geopf-raster-download", "WMS-06", ("LayerNotDefined", "BDORTHO2")),
                ("apicarto-query", "APC-04", ("503", "section=0D"))):
            text = self.scenario(skill, identifier)
            for value in values:
                self.assertIn(value, text, identifier)


if __name__ == "__main__":
    unittest.main()
