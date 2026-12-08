"""vrs-to-bq-table.sh step 2 must not write a gkm_vrs that lacks a row for each of the release's variation_identity
rows, so a translation of only the changed variations can never replace the whole table (clinvar-ingest #317 item 5).

Each test runs the real script from step 2 with fakes on PATH. The fake bq logs every call and answers by matching
the query text: $FAKE_BASE (the prior release's dataset, empty for none), $FAKE_BASE_HAS_VRS, $FAKE_STAGING_N,
$FAKE_CHANGED_N and $FAKE_COVERAGE ("missing,extra,dup" from the coverage check, quoted as bq's CSV output quotes
it). Writes and CALLs succeed.
"""

import os
import re
import stat
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "vrs-to-bq-table.sh"
DATE = "2026-11-29"
DS = "clinvar_2026_11_29_v2_7_1"
BASE = "clinvar_2026_11_22_v2_7_1"

FAKE_BQ = """#!/bin/sh
echo "bq $*" >> "$FAKE_LOG"
case " $* " in
  *" load "*) ;;
  *"WHERE release_date = DATE '2026-11-29'"*) printf 'schema_name\\nclinvar_2026_11_29_v2_7_1\\n' ;;
  *schema_on*) [ -n "$FAKE_BASE" ] && printf 'schema_name\\n%s\\n' "$FAKE_BASE" ;;
  *"table_name='gkm_vrs'"*) printf 'f0_\\n%s\\n' "$FAKE_BASE_HAS_VRS" ;;
  *"table_name='variation_vrs_changed'"*) printf 'f0_\\ntrue\\n' ;;
  *"FULL JOIN"*) printf 'f0_\\n"%s"\\n' "$FAKE_COVERAGE" ;;
  *"COUNT(*) FROM"*"gkm_vrs_changed"*) printf 'f0_\\n%s\\n' "$FAKE_STAGING_N" ;;
  *"COUNT(*) FROM"*"variation_vrs_changed"*) printf 'f0_\\n%s\\n' "$FAKE_CHANGED_N" ;;
esac
exit 0
"""

FAKE_GCLOUD = """#!/bin/sh
echo "gcloud $*" >> "$FAKE_LOG"
"""


@pytest.fixture
def run(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, text in (("bq", FAKE_BQ), ("gcloud", FAKE_GCLOUD)):
        fake = bin_dir / name
        fake.write_text(text)
        fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    log = tmp_path / "calls.log"

    def _run(base=BASE, base_has_vrs="true", staging_n="1002", changed_n="1002", coverage="0,0,0"):
        result = subprocess.run(
            [str(SCRIPT), DATE, "2"],
            check=False,
            capture_output=True,
            text=True,
            env={
                "HOME": os.environ.get("HOME", ""),
                "PATH": f"{bin_dir}:/usr/bin:/bin",
                "FAKE_LOG": str(log),
                "FAKE_BASE": base,
                "FAKE_BASE_HAS_VRS": base_has_vrs,
                "FAKE_STAGING_N": staging_n,
                "FAKE_CHANGED_N": changed_n,
                "FAKE_COVERAGE": coverage,
            },
        )
        calls = log.read_text() if log.exists() else ""
        return result.returncode, result.stdout + result.stderr, calls

    return _run


def coverage_queries(calls):
    # A query spans several lines of the log; each call's entry starts with "bq " or "gcloud ".
    return [call for call in re.split(r"\n(?=bq |gcloud )", calls) if "FULL JOIN" in call]


def test_full_replace_that_covers_the_release_loads(run):
    code, out, calls = run(base="", base_has_vrs="false", staging_n="4714192")
    assert code == 0, out
    assert f"CREATE OR REPLACE TABLE `{DS}.gkm_vrs` CLONE `{DS}.gkm_vrs_changed`" in calls
    assert len(coverage_queries(calls)) == 1
    assert f"FROM `{DS}.gkm_vrs_changed`" in coverage_queries(calls)[0]


def test_full_replace_from_a_changed_subset_stops_without_writing(run):
    # More rows short of the changed set than the load may skip, so not taken as incremental
    code, out, calls = run(staging_n="999", changed_n="1002", coverage="4713190,0,0")
    assert code != 0, out
    assert f"CREATE OR REPLACE TABLE `{DS}.gkm_vrs`" not in calls
    assert "DROP TABLE" not in calls
    assert "CALL" not in calls
    assert "4713190 variations missing" in out
    assert "gkm_vrs was not changed" in out


def test_incremental_merge_that_covers_the_release_loads(run):
    code, out, calls = run()
    assert code == 0, out
    assert "DELETE FROM" in calls and "INSERT INTO" in calls
    (query,) = coverage_queries(calls)
    assert f"`{BASE}.gkm_vrs`" in query and f"`{DS}.gkm_vrs_changed`" in query
    assert f"`{DS}.gkm_vrs`" not in query
    assert calls.index("FULL JOIN") < calls.index(f"CREATE OR REPLACE TABLE `{DS}.gkm_vrs` CLONE `{BASE}.gkm_vrs`")


def test_incremental_merge_onto_a_short_baseline_stops_without_writing(run):
    code, out, calls = run(coverage="5000,0,0")
    assert code != 0, out
    assert "CLONE" not in calls and "DELETE FROM" not in calls and "CALL" not in calls
    assert "5000 variations missing" in out


@pytest.mark.parametrize("staging_n", ["1002", "1001", "1000"])
def test_a_changed_subset_short_by_the_rows_the_load_may_skip_is_incremental(run, staging_n):
    code, out, calls = run(staging_n=staging_n, changed_n="1002", coverage=f"{1002 - int(staging_n)},0,0")
    assert code == 0, out
    assert "DELETE FROM" in calls
    (query,) = coverage_queries(calls)
    assert f"`{BASE}.gkm_vrs`" in query


@pytest.mark.parametrize("coverage, ok", [("2,0,0", True), ("3,0,0", False), ("0,1,0", False), ("0,0,1", False)])
def test_allows_only_the_rows_the_load_may_skip(run, coverage, ok):
    # A full replace with no baseline, so the check reads the staged rows alone
    code, out, calls = run(base="", base_has_vrs="false", staging_n="4714190", coverage=coverage)
    assert (code == 0) == ok, out
    assert (f"CREATE OR REPLACE TABLE `{DS}.gkm_vrs`" in calls) == ok


def test_an_incremental_merge_missing_more_than_the_load_may_skip_stops(run):
    code, out, calls = run(staging_n="1000", changed_n="1002", coverage="3,0,0")
    assert code != 0, out
    assert "CLONE" not in calls and "DELETE FROM" not in calls


def test_a_failed_coverage_query_stops_without_writing(run):
    code, out, calls = run(coverage="")
    assert code != 0, out
    assert "CLONE" not in calls and "DELETE FROM" not in calls
