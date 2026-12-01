# Transfers and integrity

Keep the resource/folder/file URL, edition, territory, format, CRS, published size/hash,
download timestamp and final HTTP response headers with each selected file. Headers may
contain several redirect responses: use the final response's values. Link relations and
MIME types distinguish catalogue feeds from downloadable files; inspect them before use.

## Resume an interrupted transfer

Resume only against the original immutable edition URL, or with the original **strong**
ETag (not one beginning `W/`). Keep the partial file and its original headers together.
Set `ETAG` to the complete original quoted ETag and `FILE_URL` to the original URL:

```bash
curl --fail --show-error --location --connect-timeout 20 --max-time 3600 \
  --continue-at - --header "If-Range: $ETAG" --dump-header resume.headers \
  --output package.zip.part "$FILE_URL"
```

Require a successful resumed range response and validate the resulting whole file. If
the resource changed, the server ignores ranges or the validator is unavailable, restart
to a **new** partial file; do not concatenate responses or suppress curl's range error.
A 416 response does not prove completion: check advertised length and archive integrity.
Keep total retries bounded (two retries), with backoff and `Retry-After` for 429/5xx.

## Check and extract

Compare the final byte count with the whole object's advertised length, not the resumed
response's remaining length: this comparison, not the archive test, shows that the
transfer is complete. Check a published checksum using its advertised algorithm. Then
test the archive and rely on the exit status, not on the printed text. For a ZIP, this
standard-library check reads every member that Python finds in the central directory,
duplicate names included. It exits non-zero on a CRC mismatch, an undecodable member, a
file without a readable end record, or bytes before the first member: a partial file
followed by the whole archive, or a cut file ending with a stored inner ZIP, which Python
would otherwise read as the archive.

```bash
python3 -I -c '
import sys, zipfile
with zipfile.ZipFile(sys.argv[1]) as archive:
    members = archive.infolist()
    start = min((member.header_offset for member in members), default=0)
    if start:
        sys.exit(f"first member at byte {start}: bytes before the archive or a cut file")
    for member in members:
        with archive.open(member) as data:
            while data.read(1 << 20):
                pass
' package.zip.part
```

`-I` keeps modules in the working directory out of the import path. The check trusts the
central directory: it ignores the sizes and CRC repeated in local headers, and does not
compare the entry count of the end record with the members it found. When unzip is
installed, also run `unzip -tq package.zip.part`, which checks both, and treat any
non-zero exit as a failed check, including 1: unzip returns 1, with "No errors detected
in compressed data", when bytes precede the archive. A `NotImplementedError` (an
unsupported method such as Deflate64) means that Python cannot test the archive, not that
it is damaged: test it with `unzip -tq` instead. Do not use `python3 -m zipfile -t`: it
prints the name of a corrupted member but still exits 0. Use `7zz t` for 7z, or the
existing reader for the format, and check its exit status the same way. For a direct
GeoTIFF/GeoPackage, inspect it with GDAL instead of treating it as an archive.

List archive members and uncompressed sizes before extracting. Reject absolute paths,
parent traversal and links escaping the new destination directory. Preserve Shapefile
sidecars. Never execute downloaded scripts. Check disk space for the expanded delivery.

Only after transfer and content checks succeed, rename the partial file to an unused
final name. For a multi-file delivery, record every expected and obtained file; a valid
single archive cannot establish that all advertised tiles were downloaded.
