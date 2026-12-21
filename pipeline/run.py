"""Command-line entry point: download -> clean -> report -> load.

Examples
--------
    python -m pipeline.run                 # newest release from the official site
    python -m pipeline.run --dry-run       # clean + quality report, no database
    python -m pipeline.run --zip path.zip  # use a zip you already have
    python -m pipeline.run --force         # reload a release already in the DB
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .clean import CleaningError, clean, clean_full, read_raw_csv, write_report
from .columns import load_columns
from .dictionary import fetch_dictionary, parse_dictionary
from .download import acquire
from .load import already_loaded, load_release
from .settings import get_settings

log = logging.getLogger("pipeline")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="College Scorecard -> PostgreSQL pipeline")
    p.add_argument("--url", help="zip URL to use instead of discovering the newest one")
    p.add_argument("--zip", type=Path, help="local zip file to use (skips downloading)")
    p.add_argument("--force", action="store_true", help="reload even if this file was loaded")
    p.add_argument("--force-download", action="store_true", help="refetch even if cached")
    p.add_argument("--dry-run", action="store_true", help="clean and report only, no database")
    p.add_argument("--dictionary", type=Path, help="local data dictionary .xlsx (skips its download)")
    p.add_argument("--skip-full", action="store_true",
                   help="load only the curated columns, not the full-width JSON table")
    args = p.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    settings = get_settings()
    specs = load_columns()

    acquired = acquire(settings.raw_dir, settings.data_page_url, url=args.url,
                       local_zip=args.zip, force_download=args.force_download)
    log.info("Release file %s (sha256 %s..., date %s)",
             acquired.zip_path.name, acquired.sha256[:12], acquired.release_date)

    # Cheap early exit: if this exact file is already in the database there
    # is nothing to do, so skip the ~30 s of full-width cleaning.
    if not (args.dry_run or args.force) and already_loaded(settings.database_url, acquired.sha256):
        log.info("Release %s is already loaded; nothing to do (use --force to reload).",
                 acquired.zip_path.name)
        return 0

    try:
        result = clean(read_raw_csv(acquired.csv_path, specs), specs)
    except CleaningError as exc:
        log.error("Cleaning failed, nothing was loaded: %s", exc)
        return 2

    # The dictionary is optional: without it the curated load still works,
    # but the full-width table and official labels are skipped.
    dictionary = None
    try:
        dict_path = args.dictionary or fetch_dictionary(settings.raw_dir)
        dictionary = parse_dictionary(dict_path)
    except Exception as exc:  # network or format problem: degrade, don't die
        log.warning("Data dictionary unavailable (%s); skipping full-width data", exc)

    full = None
    if dictionary is not None and not args.skip_full:
        full = clean_full(acquired.csv_path, dictionary.type_of)
        log.info("Full-width data: %d columns, %d unparseable numeric cells",
                 full.columns, full.invalid_cells)

    report = write_report(result, settings.reports_dir / acquired.zip_path.stem, acquired.zip_path.name)
    log.info("Quality report: %s", report)

    if args.dry_run:
        log.info("Dry run: skipping database load")
        return 0
    release_id = load_release(settings.database_url, specs, acquired, result,
                              full=full, dictionary=dictionary, force=args.force)
    log.info("Done (release_id=%s)", release_id if release_id else "unchanged")
    return 0


if __name__ == "__main__":
    sys.exit(main())
