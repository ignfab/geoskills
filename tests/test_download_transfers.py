"""Real curl transfers on loopback, including safe range resume and changed editions, and
the documented ZIP check, which must exit non-zero on a CRC mismatch, a truncated archive
or bytes before the first member."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
import warnings
import zipfile

from skill_examples import read_example


class ArchiveServer(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.requests.append(dict(self.headers))
        content = self.server.archive
        range_header = self.headers.get("Range")
        if range_header and self.headers.get("If-Range") == self.server.etag:
            start = int(range_header.removeprefix("bytes=").removesuffix("-"))
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{len(content)-1}/{len(content)}")
            content = content[start:]
        else:
            self.send_response(200)
        self.send_header("ETag", self.server.etag)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, *args):
        pass


@unittest.skipUnless(shutil.which("curl") and shutil.which("bash"), "curl and bash required")
class TransferTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.output = Path(self.temp.name)
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("data.csv", "id,value\n01,42\n")
        self.archive = buffer.getvalue()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), ArchiveServer)
        self.server.archive, self.server.etag, self.server.requests = self.archive, '"edition-1"', []
        self.addCleanup(self.server.server_close)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(self.server.shutdown)

    def run_recipe(self, resume=False):
        reference, heading = (("references/transfers.md", "## Resume an interrupted transfer") if resume
                              else ("SKILL.md", "## Download a selected file"))
        recipe = read_example("geopf-file-download/" + reference, heading, language="bash")
        env = dict(os.environ, FILE_URL=f"http://127.0.0.1:{self.server.server_port}/archive.zip",
                   ETAG='"edition-1"', NO_PROXY="127.0.0.1", no_proxy="127.0.0.1")
        return subprocess.run(["bash", "-eu", "-c", recipe], cwd=self.output, env=env,
                              capture_output=True, text=True, timeout=15)

    def test_download_and_archive_integrity(self):
        result = self.run_recipe()
        self.assertEqual(result.returncode, 0, result.stderr)
        target = self.output / "package.zip.part"
        self.assertEqual(target.read_bytes(), self.archive)
        with zipfile.ZipFile(target) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(archive.read("data.csv"), b"id,value\n01,42\n")

    def test_resume_matches_original_bytes(self):
        target = self.output / "package.zip.part"
        target.write_bytes(self.archive[:50])
        result = self.run_recipe(resume=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(target.read_bytes(), self.archive)
        self.assertEqual(self.server.requests[-1]["Range"], "bytes=50-")
        self.assertEqual(self.server.requests[-1]["If-Range"], '"edition-1"')

    def test_changed_edition_cannot_be_appended_to_partial_file(self):
        target = self.output / "package.zip.part"
        target.write_bytes(self.archive[:50])
        self.server.etag = '"edition-2"'
        result = self.run_recipe(resume=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(target.read_bytes(), self.archive[:50])


@unittest.skipUnless(shutil.which("bash") and shutil.which("python3"), "bash and python3 required")
class ZipCheckTests(unittest.TestCase):
    """An agent trusts the exit status of the documented ZIP check, so damage must fail it."""

    CHECKS = (("SKILL.md", "## Validate the output"),
              ("references/transfers.md", "## Check and extract"))

    @staticmethod
    def build(members, compression=zipfile.ZIP_STORED, comment=b""):
        buffer = io.BytesIO()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # duplicate names are built on purpose
            with zipfile.ZipFile(buffer, "w", compression) as archive:
                for name, data in members:
                    archive.writestr(name, data)
                archive.comment = comment
        return buffer.getvalue()

    @staticmethod
    def damage(archive):
        """Change one stored byte of the first member: same length, wrong CRC-32."""
        offset = archive.index(b"id,value")
        return archive[:offset] + b"I" + archive[offset + 1:]

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.output = Path(self.temp.name)
        csv = b"id,value\n01,42\n"
        valid = self.build([("data.csv", csv)])
        inner = self.build([("layer.csv", csv)])
        outer = self.build([("part1.zip", inner), ("part2.zip", inner)])
        unsupported = bytearray(valid)
        # Compression method of the local and the central header set to 9, Deflate64.
        for field in (8, valid.index(b"PK\x01\x02") + 10):
            unsupported[field:field + 2] = (9).to_bytes(2, "little")
        # (case, archive, accepted, text expected in the output)
        self.cases = (
            ("valid", valid, True, None),
            ("valid, deflated, with an archive comment",
             self.build([("data.csv", csv * 50)], zipfile.ZIP_DEFLATED, b"IGN delivery"), True, None),
            ("CRC mismatch", self.damage(valid), False, "data.csv"),
            # Transfer cut short: the central directory at the end of the file is missing.
            ("truncated", valid[:len(valid) // 2], False, None),
            # Cut after a stored inner ZIP: Python finds that ZIP's end record and reads the
            # file as the inner archive with bytes in front of it.
            ("cut after a stored inner ZIP", outer[:outer.index(inner) + len(inner)], False, None),
            # A broken resume that wrote the whole archive after the first bytes.
            ("partial bytes before the whole archive", valid[:50] + valid, False, None),
            # testzip() opens members by name, so it reads only the last copy of a name.
            ("duplicate name, first copy damaged",
             self.damage(self.build([("data.csv", csv), ("data.csv", csv)])), False, "data.csv"),
            # Python cannot decompress Deflate64: the check must fail, and say why.
            ("unsupported method", bytes(unsupported), False, "NotImplementedError"),
        )

    def run_check(self, check, content):
        (self.output / "package.zip.part").write_bytes(content)
        return subprocess.run(["bash", "-eu", "-c", check], cwd=self.output,
                              capture_output=True, text=True, timeout=15)

    def test_documented_zip_check_fails_on_damaged_archives(self):
        for reference, heading in self.CHECKS:
            with self.subTest(reference=reference):
                check = read_example("geopf-file-download/" + reference, heading, language="bash")
                for case, content, accepted, expected in self.cases:
                    with self.subTest(archive=case):
                        result = self.run_check(check, content)
                        output = result.stdout + result.stderr
                        if accepted:
                            self.assertEqual(result.returncode, 0, output)
                        else:
                            self.assertNotEqual(result.returncode, 0, f"{case} accepted: {output}")
                        if expected:
                            self.assertIn(expected, output)
