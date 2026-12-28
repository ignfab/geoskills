"""Check CSV fidelity and upload size limits, including quoted multiline records."""
import csv
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest

from skill_examples import run_example, skill_dir

MODULE = skill_dir("geopf-geocoding") / "scripts/split_csv.py"
spec = importlib.util.spec_from_file_location("split_csv", MODULE)
splitter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(splitter)


class SplitCSVTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "input.csv"
        self.output = self.root / "chunks"
        self.rows = [["id", "address", "postcode"], ["1", "Saint-Mandé, centre\nsecond line", "01000"],
                     ["2", 'Street "with quotes"', "00100"], ["3", "é" * 20, ""], ["4", "", ""]]

    def write(self, delimiter=","):
        with self.source.open("w", encoding="utf-8-sig", newline="") as handle:
            csv.writer(handle, delimiter=delimiter).writerows(self.rows)

    def test_record_and_byte_boundaries(self):
        self.write()
        original = self.source.read_bytes()
        paths = splitter.split_csv(self.source, self.output, max_rows=2, max_bytes=100)
        recovered = []
        for path in paths:
            self.assertLessEqual(path.stat().st_size, 100)
            self.assertTrue(path.read_bytes().startswith(splitter.BOM))
            with path.open(encoding="utf-8-sig", newline="") as handle:
                records = list(csv.reader(handle))
            self.assertEqual(records[0], self.rows[0])
            self.assertLessEqual(len(records) - 1, 2)
            recovered.extend(records[1:])
        self.assertEqual(recovered, self.rows[1:])
        self.assertEqual(self.source.read_bytes(), original)

    def test_semicolon_input(self):
        self.write(";")
        paths = splitter.split_csv(self.source, self.output, delimiter=";")
        with paths[0].open(encoding="utf-8-sig", newline="") as handle:
            self.assertEqual(list(csv.reader(handle)), self.rows)

    def test_existing_output_is_preserved(self):
        self.write()
        self.output.mkdir()
        sentinel = self.output / "keep.txt"
        sentinel.write_text("keep")
        with self.assertRaises(FileExistsError):
            splitter.split_csv(self.source, self.output)
        self.assertEqual(sentinel.read_text(), "keep")

    def test_oversized_record_is_rejected(self):
        self.write()
        with self.assertRaisesRegex(ValueError, "exceeds the byte limit"):
            splitter.split_csv(self.source, self.output, max_bytes=30)

    def test_bad_csv_is_rejected(self):
        self.source.write_text('id,address\n1,"unterminated\n')
        with self.assertRaises(csv.Error):
            splitter.split_csv(self.source, self.output)

    def test_header_only(self):
        self.source.write_text("id,address\n")
        self.assertEqual(splitter.split_csv(self.source, self.output), [])

    def test_wrong_column_count(self):
        self.source.write_text("id,address\n1,street,unexpected\n")
        with self.assertRaisesRegex(ValueError, "wrong number of columns"):
            splitter.split_csv(self.source, self.output)

    def test_only_the_kept_columns_are_written(self):
        self.write()
        paths = splitter.split_csv(self.source, self.output, max_rows=2, keep=["postcode", "id"])
        self.assertEqual(len(paths), 2)
        recovered = []
        for path in paths:
            self.assertNotIn("Saint-Mandé", path.read_text(encoding="utf-8-sig"))
            with path.open(encoding="utf-8-sig", newline="") as handle:
                header, *records = csv.reader(handle)
            self.assertEqual(header, ["postcode", "id"])
            recovered.extend(records)
        self.assertEqual(recovered, [["01000", "1"], ["00100", "2"], ["", "3"], ["", "4"]])

    def test_unknown_or_ambiguous_kept_columns_write_nothing(self):
        self.source.write_text("id,name,name\n1,a,b\n")
        for keep in (["id", "phone"], ["name"], ["id", "id"]):
            with self.subTest(keep=keep), self.assertRaisesRegex(ValueError, "olumn to keep"):
                splitter.split_csv(self.source, self.output, keep=keep)
        self.assertFalse(self.output.exists())


class LocalJoinTests(unittest.TestCase):
    """The documented join of reduced uploads with the original file."""
    CLIENTS = ("id,nom,telephone,adresse,cp\n001,Zoé Martin,0600000001,73 avenue de Paris,94160\n"
               "002,Luc Petit,0600000002,rue imaginaire,00000\n")
    # The service may return the rows in another order; the join relies on the ID only.
    RESULTS = ("id,adresse,cp,longitude,latitude,result_status\n002,rue imaginaire,00000,,,not-found\n"
               "001,73 avenue de Paris,94160,2.424573,48.845726,ok\n")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.temp.name)

    def join(self, clients, results):
        Path("clients.csv").write_text(clients, encoding="utf-8")
        Path("adresses_geocodees.csv").write_text(results, encoding="utf-8")
        run_example("geopf-geocoding/references/batch-csv.md", "## Upload only the needed columns", {})
        with open("clients_geocodes.csv", encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle))

    def test_the_join_keeps_every_source_row_and_column(self):
        rows = self.join(self.CLIENTS, self.RESULTS)
        self.assertEqual([(r["id"], r["nom"], r["telephone"], r["longitude"], r["result_status"]) for r in rows],
                         [("001", "Zoé Martin", "0600000001", "2.424573", "ok"),
                          ("002", "Luc Petit", "0600000002", "", "not-found")])
        self.assertEqual(Path("clients.csv").read_text(encoding="utf-8"), self.CLIENTS)

    def test_an_unsafe_join_stops_without_output(self):
        missing = self.RESULTS.replace("002,rue imaginaire,00000,,,not-found\n", "")
        repeated = self.CLIENTS.replace("002,", "001,")
        collision = self.CLIENTS.replace("telephone", "longitude")
        for clients, results in ((self.CLIENTS, missing), (repeated, self.RESULTS), (collision, self.RESULTS)):
            with self.subTest(clients=clients, results=results), self.assertRaises(SystemExit):
                self.join(clients, results)
            self.assertFalse(Path("clients_geocodes.csv").exists())


if __name__ == "__main__":
    unittest.main()
