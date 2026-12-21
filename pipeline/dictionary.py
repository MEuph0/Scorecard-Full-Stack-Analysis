"""Download and parse the official College Scorecard data dictionary.

The dictionary (CollegeScorecardDataDictionary.xlsx) describes all ~3,400
columns: a plain-English name, a category (cost, earnings, completion...),
a data type, and for category columns the meaning of each code.

We use it for three things:
  1. the `data_dictionary` table, so the website can build its menus of
     "sections of data" straight from the database;
  2. typing the full set of columns stored in `institution_metrics_full`
     (an "integer" column is parsed as a number, a "string" stays text);
  3. official labels for the lookup tables (code 3 -> "Private for-profit").

Like the data file, its link is discovered on the official documentation
page, so a renamed or updated dictionary is picked up on the next run.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin

import pandas as pd
import requests

from .download import USER_AGENT, sha256_of

log = logging.getLogger(__name__)

DOCS_PAGE_URL = "https://collegescorecard.ed.gov/data/data-documentation/"
DICT_LINK_RE = re.compile(r"""href=["']([^"']*DataDictionary[^"']*\.xlsx)["']""", re.I)
SHEET = "Institution_Data_Dictionary"


@dataclass(frozen=True)
class Dictionary:
    path: Path
    sha256: str
    variables: pd.DataFrame  # one row per column of the data file
    values: pd.DataFrame     # one row per (variable, code) label

    def type_of(self, variable: str) -> str | None:
        hit = self.variables.loc[self.variables["variable"] == variable.upper(), "api_type"]
        return hit.iloc[0] if not hit.empty else None

    def labels_for(self, variable: str) -> dict[int, str]:
        v = self.values[self.values["variable"] == variable.upper()]
        return dict(zip(v["code"].astype(int), v["label"]))


def fetch_dictionary(raw_dir: Path, page_url: str = DOCS_PAGE_URL, url: str | None = None) -> Path:
    """Download the dictionary (small, ~1 MB, so we refetch each run)."""
    with requests.Session() as s:
        s.headers["User-Agent"] = USER_AGENT
        if url is None:
            resp = s.get(page_url, timeout=60)
            resp.raise_for_status()
            links = DICT_LINK_RE.findall(resp.text)
            if not links:
                raise RuntimeError(f"No data dictionary link found on {page_url}")
            url = urljoin(page_url, links[0])
        raw_dir.mkdir(parents=True, exist_ok=True)
        dest = raw_dir / Path(url).name
        with s.get(url, timeout=120) as resp:
            resp.raise_for_status()
            dest.write_bytes(resp.content)
    log.info("Data dictionary: %s", dest.name)
    return dest


def parse_dictionary(path: Path) -> Dictionary:
    raw = pd.read_excel(path, sheet_name=SHEET, dtype=str)
    raw.columns = [c.strip() for c in raw.columns]
    # The sheet lists a variable once, then its code labels on the rows below
    # with the variable cell left blank. Forward-fill gives every label row
    # its variable name.
    raw["variable"] = raw["VARIABLE NAME"].ffill().str.strip().str.upper()

    first = raw[raw["VARIABLE NAME"].notna()]
    variables = pd.DataFrame({
        "variable": first["variable"],
        "description": first["NAME OF DATA ELEMENT"].str.split("\n").str[0].str.strip(),
        "category": first["dev-category"],
        "api_name": first["developer-friendly name"],
        "api_type": first["API data type"],
        "source": first["SOURCE"],
        "shown_on_site": first["SHOWN/USE ON SITE"].fillna("").str.lower().eq("yes"),
        "notes": first["NOTES"],
    }).drop_duplicates("variable").reset_index(drop=True)

    lab = raw[raw["VALUE"].notna() & raw["LABEL"].notna()]
    lab = lab[pd.to_numeric(lab["VALUE"], errors="coerce").notna()]
    values = pd.DataFrame({
        "variable": lab["variable"],
        "code": pd.to_numeric(lab["VALUE"]).astype(int),
        "label": lab["LABEL"].str.strip(),
    }).drop_duplicates(["variable", "code"]).reset_index(drop=True)

    log.info("Dictionary: %d variables, %d code labels", len(variables), len(values))
    return Dictionary(path, sha256_of(path), variables, values)
