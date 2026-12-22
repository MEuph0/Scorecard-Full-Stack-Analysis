"""Unit tests for the cleaning rules, using a 3-row fixture of edge cases.

Each test pins down one rule from docs/DESIGN.md, so if a rule is changed
on purpose the failing test shows exactly which behaviour moved.
"""
from pathlib import Path

import pandas as pd
import pytest

from pipeline.clean import CleaningError, clean, read_raw_csv
from pipeline.columns import load_columns

FIXTURE = Path(__file__).parent / "fixtures" / "Most-Recent-Cohorts-Institution_01012099.csv"
SPECS = load_columns()


@pytest.fixture(scope="module")
def result():
    return clean(read_raw_csv(FIXTURE, SPECS), SPECS)


def row(df, unitid):
    return df.set_index("unitid").loc[unitid]


def test_reads_only_configured_columns():
    df = read_raw_csv(FIXTURE, SPECS)
    assert "SOME_UNUSED_COL" not in df.columns


def test_leading_zeros_survive(result):
    harvard = row(result.institution, 166027)
    assert harvard["zip"] == "02138"
    assert harvard["opeid8"] == "00215500"


def test_text_is_trimmed_and_normalized(result):
    tiny = row(result.institution, 499999)
    assert tiny["name"] == "Tiny Beauty Academy"
    assert row(result.institution, 166027)["state"] == "MA"
    assert row(result.institution, 100654)["website"] == "www.aamu.edu"


def test_null_and_suppressed_both_become_missing(result):
    harvard = row(result.metrics, 166027)
    assert pd.isna(harvard["median_earnings_10yr"])  # PrivacySuppressed
    assert pd.isna(harvard["act_mid"])  # NULL


def test_suppressed_fields_records_the_difference(result):
    harvard = row(result.metrics, 166027)
    assert "median_earnings_10yr" in harvard["suppressed_fields"]
    assert "median_debt_completers" in harvard["suppressed_fields"]
    assert "act_mid" not in harvard["suppressed_fields"]  # plain NULL, not suppressed


def test_net_price_merges_public_and_private(result):
    assert row(result.metrics, 100654)["avg_net_price"] == 14982  # public column
    assert row(result.metrics, 166027)["avg_net_price"] == 15729  # private column
    assert "avg_net_price" in row(result.metrics, 499999)["suppressed_fields"]


def test_rate_out_of_range_is_nulled_and_counted(result):
    assert pd.isna(row(result.metrics, 499999)["admission_rate"])
    rep = next(r for r in result.reports if r.target == "admission_rate")
    assert rep.out_of_range == 1


def test_bad_bool_is_nulled_and_counted(result):
    assert pd.isna(row(result.institution, 499999)["is_operating"])
    rep = next(r for r in result.reports if r.target == "is_operating")
    assert rep.invalid == 1 and "yes" in rep.invalid_examples


def test_types(result):
    aamu = row(result.metrics, 100654)
    assert aamu["undergrad_enrollment"] == 5196
    assert float(aamu["median_debt_all"]) == 15250.5
    assert row(result.metrics, 499999)["tuition_in_state"] == 12001  # rounded
    assert row(result.institution, 100654)["is_hbcu"] is True or row(result.institution, 100654)["is_hbcu"] == True  # noqa: E712


def test_duplicate_unitid_is_fatal():
    df = read_raw_csv(FIXTURE, SPECS)
    with pytest.raises(CleaningError, match="Duplicate"):
        clean(pd.concat([df, df.iloc[[0]]], ignore_index=True), SPECS)


def test_missing_column_is_fatal(tmp_path):
    df = pd.read_csv(FIXTURE, dtype=str).drop(columns=["ADM_RATE"])
    path = tmp_path / "x.csv"
    df.to_csv(path, index=False)
    with pytest.raises(CleaningError, match="ADM_RATE"):
        read_raw_csv(path, SPECS)


def test_modern_tokens_PS_and_NA(result):
    """Nov 2026 release spells suppression "PS" and nulls "NA"."""
    tiny = row(result.metrics, 499999)
    assert pd.isna(tiny["median_earnings_6yr"])
    assert "median_earnings_6yr" in tiny["suppressed_fields"]  # PS
    assert "act_mid" not in tiny["suppressed_fields"]  # NA is a plain null
    rep = next(r for r in result.reports if r.target == "median_earnings_6yr")
    assert rep.invalid == 0


def test_child_records_link_to_parent(result):
    """8-digit UNITID = parent's 6-digit UNITID + 2 digits (only if the parent is in the file)."""
    inst = result.institution.set_index("unitid")
    assert inst.loc[10065401, "parent_unitid"] == 100654
    assert pd.isna(inst.loc[77777701, "parent_unitid"])  # parent 777777 not in file
    assert pd.isna(inst.loc[100654, "parent_unitid"])


def test_full_width_typing_uses_dictionary_types():
    import json
    from pipeline.clean import clean_full
    types = {"UNITID": "integer", "ADM_RATE": "float", "ZIP": "string", "MD_EARN_WNE_P6": "integer"}
    full = clean_full(FIXTURE, types.get)
    rows = {r["UNITID"]: r for r in map(json.loads, full.json_rows)}
    assert rows[100654]["ADM_RATE"] == 0.6622  # number, not text
    assert rows[166027]["ZIP"] == "02138"  # text keeps leading zero
    assert rows[499999]["MD_EARN_WNE_P6"] is None  # PS -> null in JSON...
    assert "MD_EARN_WNE_P6" in full.suppressed[2]  # ...and listed as suppressed


def test_full_width_output_does_not_depend_on_slice_size(monkeypatch):
    """Slicing saves memory. It must not change how a column is typed in some rows."""
    import pipeline.clean as c
    types = {"UNITID": "integer", "ADM_RATE": "float", "ZIP": "string", "MD_EARN_WNE_P6": "integer"}
    whole = c.clean_full(FIXTURE, types.get)
    monkeypatch.setattr(c, "JSON_SLICE_ROWS", 1)
    assert c.clean_full(FIXTURE, types.get).json_rows == whole.json_rows
