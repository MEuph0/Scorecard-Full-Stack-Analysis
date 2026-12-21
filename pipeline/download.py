"""Stage 1: find, download and unpack the newest institution-level release.

Design notes
------------
* Discovery, not a hard-coded URL. Each release has a new file name such as
  Most-Recent-Cohorts-Institution_05192025.zip. We read the official data page
  and pick the newest matching link, so rerunning the pipeline after a release
  just works. A --url override exists for when the page layout changes.
* Cache by file name. Release names carry their date, so if the zip is already
  on disk we reuse it instead of downloading ~50 MB again.
* Fingerprint with SHA-256. The hash, not the file name, is how the loader
  decides "have I loaded exactly this data before?" (see load.py).
* Safe extraction. We extract only the one CSV we need and write it under a
  name we choose, never a path taken from inside the zip. That avoids the
  "zip slip" problem, where an archive entry like ../../etc/x escapes the
  target folder.
"""
from __future__ import annotations

import hashlib
import logging
import re
import zipfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from urllib.parse import urljoin

import requests

log = logging.getLogger(__name__)

# Matches links like ".../Most-Recent-Cohorts-Institution_05192025.zip".
ZIP_LINK_RE = re.compile(
    r"""href=["']([^"']*Most-Recent-Cohorts-Institution[^"']*\.zip)["']""", re.I
)
# Release date embedded in the file name as MMDDYYYY.
DATE_IN_NAME_RE = re.compile(r"(\d{2})(\d{2})(\d{4})")
USER_AGENT = "scorecard-pipeline/1.0 (+https://collegescorecard.ed.gov/data/)"


@dataclass(frozen=True)
class AcquiredFile:
    source_url: str | None
    zip_path: Path
    csv_path: Path
    sha256: str
    release_date: date | None


def release_date_from_name(name: str) -> date | None:
    m = DATE_IN_NAME_RE.search(Path(name).stem)
    if not m:
        return None
    month, day, year = map(int, m.groups())
    try:
        return date(year, month, day)
    except ValueError:
        return None


def find_latest_zip_url(page_url: str, session: requests.Session) -> str:
    resp = session.get(page_url, timeout=60)
    resp.raise_for_status()
    links = {urljoin(page_url, href) for href in ZIP_LINK_RE.findall(resp.text)}
    if not links:
        raise RuntimeError(
            f"No 'Most-Recent-Cohorts-Institution*.zip' link found on {page_url}. "
            "The page layout may have changed: pass --url with the zip link."
        )
    # Newest release date wins; undated names sort first.
    latest = max(links, key=lambda u: (release_date_from_name(u) or date.min, u))
    log.info("Found %d candidate link(s); newest is %s", len(links), latest)
    return latest


def download(url: str, dest_dir: Path, session: requests.Session, force: bool = False) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / Path(url.split("?")[0]).name
    if dest.exists() and not force:
        log.info("Using cached %s (pass --force-download to refetch)", dest.name)
        return dest
    tmp = dest.with_suffix(dest.suffix + ".part")
    log.info("Downloading %s", url)
    with session.get(url, stream=True, timeout=300) as resp:
        resp.raise_for_status()
        with open(tmp, "wb") as fh:
            for chunk in resp.iter_content(chunk_size=1 << 20):
                fh.write(chunk)
    # Rename only after a complete download, so a crash never leaves a
    # half-written file that looks like a valid cache hit next time.
    tmp.replace(dest)
    return dest


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_institution_csv(zip_path: Path, dest_dir: Path) -> Path:
    with zipfile.ZipFile(zip_path) as zf:
        members = [
            m for m in zf.namelist()
            if re.search(r"Most-Recent-Cohorts-Institution[^/]*\.csv$", m, re.I)
        ]
        if not members:
            raise RuntimeError(f"No institution CSV inside {zip_path.name}: {zf.namelist()}")
        member = members[0]
        dest_dir.mkdir(parents=True, exist_ok=True)
        out = dest_dir / (zip_path.stem + ".csv")  # our name, not the archive's
        if not out.exists():
            with zf.open(member) as src, open(out, "wb") as dst:
                while chunk := src.read(1 << 20):
                    dst.write(chunk)
        return out


def acquire(
    raw_dir: Path,
    page_url: str,
    url: str | None = None,
    local_zip: Path | None = None,
    force_download: bool = False,
) -> AcquiredFile:
    """Return the institution CSV for the requested (default: newest) release."""
    if local_zip is not None:
        zip_path, source_url = local_zip, None
    else:
        with requests.Session() as session:
            session.headers["User-Agent"] = USER_AGENT
            source_url = url or find_latest_zip_url(page_url, session)
            zip_path = download(source_url, raw_dir, session, force=force_download)

    csv_path = extract_institution_csv(zip_path, raw_dir / "extracted")
    return AcquiredFile(
        source_url=source_url,
        zip_path=zip_path,
        csv_path=csv_path,
        sha256=sha256_of(zip_path),
        release_date=release_date_from_name(zip_path.name),
    )
