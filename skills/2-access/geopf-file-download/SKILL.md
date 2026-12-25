---
name: geopf-file-download
description: Discovers and downloads ready-made dataset archives and tiles from the French Géoplateforme Download API, selecting territory, edition, format and CRS and checking partial transfers. Use for bulk IGN file deliveries or offline product packages. Use geopf-wfs-download for filtered features and geopf-raster-download for map images.
license: MIT
---

# Download Géoplateforme files

Entry point: `https://data.geopf.fr/telechargement/capabilities` (Atom). Discover resources,
their edition/territory folders, then advertised file links. A territory/polygon filter
selects packages; it does not clip their contents to that polygon.

## Prerequisites

Check `curl --version` for transfers and Python 3 for the standard-library feed helper.
Only the selected archive format needs a reader: ZIP can use existing Python's `zipfile`
module or `unzip`; 7z uses `7zz`.
Reuse GDAL for the downloaded layers/tiles' spatial checks; catalogue discovery does not
need it. If missing, give the user only the stage's Debian/Ubuntu command:
`sudo apt install curl`, `sudo apt install python3`, `sudo apt install gdal-bin`,
`sudo apt install unzip` or `sudo apt install 7zip` (recent releases).
Do not require archive tools for a direct GeoTIFF/GeoPackage. Report pending content
checks if a reader is unavailable; a successful transfer alone is not validated geodata.
**Never install software yourself.** Do not launch interactive setup or login commands.

## Discover before downloading

```bash
curl --fail --show-error --location --max-time 60 \
  'https://data.geopf.fr/telechargement/capabilities?page=1&limit=10' \
  --output capabilities.xml
python3 scripts/inspect_feed.py capabilities.xml
```

Script paths are relative to this skill directory. Follow the advertised resource and
folder links, retaining the query filters when advancing pages. Read `gpf_dl:page`,
`pagesize` and `totalentries`; page numbers start at 1, limit is at most 50. Do not claim
the first page is the full catalogue. Use a bounded search and narrow it if necessary.

Confirm edition, coverage, format, CRS, licence and expected size from metadata before
choosing file links. Never assemble a product filename from memory. Download only the
requested selection and retain its source URLs and timestamps in a manifest.

## Download a selected file

Set `FILE_URL` to the advertised HTTPS file link. Choose an unused local basename.
Run in the foreground; the progress meter remains visible:

```bash
curl --fail --show-error --location --connect-timeout 20 --max-time 3600 \
  --retry 2 --retry-max-time 120 --dump-header package.headers \
  --output package.zip.part "$FILE_URL"
```

Use the actual archive extension from metadata. Validate before renaming `.part` to the
final name. For interrupted transfers and safe resume, read the reference below; do not
blindly append bytes from an updated edition. Honour `Retry-After` and stop after bounded
retries. A failed transfer remains partial, even if a file exists.

## Validate the output

Compare the byte length with the whole object's advertised length (this shows that the
transfer is complete) and check any published checksum. Then test the archive and rely on
the exit status, not on the printed text; a failed check leaves the download partial. For a
ZIP, run the standard-library check below, which exits non-zero on a CRC mismatch, an
unreadable archive or bytes before the first member, and, when unzip is installed, also
`unzip -tq package.zip.part`, which checks local headers too. Any non-zero exit fails the
check, including unzip's 1. A Python `NotImplementedError` (an unsupported method such as
Deflate64) means Python cannot test the archive: rely on `unzip -tq`. Do not use
`python3 -m zipfile -t`, which reports a corrupted member but exits 0. For 7z, use `7zz t`.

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

Then inspect the expected layers/tiles with GDAL. Verify nonempty content, CRS, extent and
a plausible count/resolution. Missing checksums mean authenticity was not checked that
way; a locally computed hash is only a local fingerprint. Do not extract into an existing
dataset or overwrite user files.

## Report the result

Report source/edition/date, selected files, bytes, format/CRS/coverage, validation results
and partial or unavailable packages. Preserve the manifest for later reproducibility.

## References

- [Transfers and integrity](references/transfers.md) — resume, archive checks and manifests.
- [Official Download API guide](https://cartes.gouv.fr/aide/fr/guides-utilisateur/utiliser-les-services-de-la-geoplateforme/telechargement/).
