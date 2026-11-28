"""The change events (1.3.0, section changeEvent) are built and exported where the contract says.

vrs-to-bq-table.sh must call gkm_change_events after gkm_change_log (it reads that log) and before
gkm_delta_build (which copies this release's events into delta_gkm_change_event). export-gkm-dicts.sh
must export the whole gkm_change_event table for a full and delta_gkm_change_event for a delta, as the
key/value NDJSON the assembler reads (changeEvent-*.ndjson.gz, key field "key", value field "value").

Each test runs the real script with a fake bq on PATH that logs every call and succeeds.
"""

import os
import stat
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
DATE = "2026-12-06"
DATASET = "clinvar_2026_12_06_v2_7_1"

FAKE_BQ = """#!/bin/sh
printf 'bq %s\\n' "$*" | tr '\\n' ' ' >> "$FAKE_LOG"
echo >> "$FAKE_LOG"
"""


@pytest.fixture
def fake_bq(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "bq"
    fake.write_text(FAKE_BQ)
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    return tmp_path


def run(tmp_path, script, *args):
    log = tmp_path / "calls.log"
    env = {**os.environ, "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "FAKE_LOG": str(log)}
    proc = subprocess.run([str(SCRIPTS / script), *args], env=env, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return log.read_text().splitlines()


def test_change_events_run_between_the_change_log_and_the_delta_build(fake_bq):
    calls = run(fake_bq, "vrs-to-bq-table.sh", DATE, "3")
    procs = [c.split("clinvar_ingest.")[1].split("`")[0] for c in calls if "CALL `clinvar_ingest." in c]
    assert procs[-3:] == ["gkm_change_log", "gkm_change_events", "gkm_delta_build"], procs
    assert f"gkm_change_events`('{DATE}')" in " ".join(calls)


@pytest.mark.parametrize("delta, table", [(False, "gkm_change_event"), (True, "delta_gkm_change_event")])
def test_change_events_are_exported_last_as_key_value_ndjson(fake_bq, delta, table):
    calls = run(fake_bq, "export-gkm-dicts.sh", DATASET, "clinvar-gkm", "gkm-dicts", *(["--delta"] if delta else []))
    exports = [c for c in calls if "EXPORT DATA" in c or " extract " in c]
    last = exports[-1]
    assert "uri='gs://clinvar-gkm/gkm-dicts/changeEvent-*.ndjson.gz'" in last
    assert f"FROM `{DATASET}.{table}` e" in last
    assert "SELECT e.id AS key," in last and "AS value" in last
    assert sum("changeEvent-" in c for c in calls) == 1


def test_the_change_events_line_follows_the_schema_version():
    """gkm_change_events carries events forward only within its line, named by a constant in the proc. It must
    be the line of the assembler's SCHEMA_VERSION, or a new minor's checkpoint would inherit the old line's events."""
    import re
    major, minor = re.search(r'^SCHEMA_VERSION = "(\d+)\.(\d+)\.\d+"$',
                             (SCRIPTS / "assemble-gkm-dicts.py").read_text(), re.M).groups()
    proc = (SCRIPTS.parent / "procedures/gkm-change-events-proc.sql").read_text()
    assert re.search(r"DECLARE line STRING DEFAULT '([^']+)';", proc).group(1) == f"v{major}/{major}.{minor}"
