"""Runtime settings, read from environment variables with safe defaults.

Why environment variables: the same code runs on a laptop, in CI, or on a
server behind the future website. Only the settings change, never the code,
and passwords never get committed to git.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# The official College Scorecard data page. The downloader reads this page to
# find the newest "Most Recent Institution-Level Data" zip, so a new federal
# release is picked up without editing any code.
DATA_PAGE_URL = "https://collegescorecard.ed.gov/data/"


@dataclass(frozen=True)
class Settings:
    database_url: str
    data_dir: Path
    data_page_url: str

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def reports_dir(self) -> Path:
        return self.data_dir / "reports"


def get_settings() -> Settings:
    return Settings(
        database_url=os.environ.get(
            "DATABASE_URL", "postgresql://scorecard:scorecard@localhost:5432/scorecard"
        ),
        data_dir=Path(os.environ.get("SCORECARD_DATA_DIR", PROJECT_ROOT / "data")),
        data_page_url=os.environ.get("SCORECARD_DATA_PAGE", DATA_PAGE_URL),
    )
