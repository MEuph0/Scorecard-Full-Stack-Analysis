"""Build every written report from the release that is in the database.

    python -m dashboard.build_reports

A new report is one module with a build(schools) function and one line in REPORTS.
"""
from __future__ import annotations

from dashboard import report_bachelors, report_two_year
from dashboard.data import load_schools
from pipeline.settings import PROJECT_ROOT

OUT = PROJECT_ROOT / "docs" / "report"
REPORTS = {"index.html": report_bachelors.build, "two-year.html": report_two_year.build}


def main() -> None:
    schools = load_schools()
    # Build all before writing any, so a failed claim never leaves half an update.
    pages = {name: build(schools) for name, build in REPORTS.items()}
    OUT.mkdir(parents=True, exist_ok=True)
    for name, page in pages.items():
        (OUT / name).write_text(page, encoding="utf-8")
        print(f"Wrote docs/report/{name} ({len(page) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
