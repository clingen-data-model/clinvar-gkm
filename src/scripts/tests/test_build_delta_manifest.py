"""build-delta-manifest.py: the delta manifest and, with --baseline, the release's baseline_release, which
release-gkm-delta.sh writes into the delta bundle's root, so the bundle and the manifest agree (one query, schema_on).
The change events of the release are counted like any other section, all adds.

Each test runs the real script with a fake bq on PATH that answers each query from FAKE_BQ_ANSWERS: a JSON list of
[substring, exit code, stdout], the first whose substring is in the call wins (no match: exit 1). Every call is
logged to FAKE_LOG."""

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "build-delta-manifest.py"

FAKE_BQ = """#!/usr/bin/python3
import json, os, sys
call = " ".join(sys.argv[1:])
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write("bq " + call.replace("\\n", " ") + "\\n")
for needle, code, out in json.loads(os.environ.get("FAKE_BQ_ANSWERS", "[]")):
    if needle in call:
        if out:
            print(out)
        sys.exit(code)
print("fake bq: no answer for: " + call, file=sys.stderr)
sys.exit(1)
"""

DATE, PREV, VERSION = "2026-12-06", "2026-11-29", "v2_7_1"
DS = "clinvar_2026_12_06_v2_7_1"


def pair(baseline=PREV):
    return ["prev_release_date", 0, json.dumps([{"compare": DATE, "baseline": baseline}])]


def answers(events=3):
    return [
        pair(),
        ["schema_name AS ds", 0, json.dumps([{"ds": "clinvar_2026_11_29_v2_7_1"}])],
        ["SELECT table_name, change_type, pk", 0, json.dumps([
            {"table_name": "gkm_dict_scv", "change_type": "A", "pk": "clinvar.submission:SCV1.2"},
            {"table_name": "gkm_dict_scv", "change_type": "D", "pk": "clinvar.submission:SCV1.1"},
            {"table_name": "gkm_dict_vcv", "change_type": "U", "pk": "VCV1.1"},
        ])],
        ["cl.change_type", 0, "[]"],
        ["gkm_pipeline_version", 0, json.dumps([{"a": "1.3.0"}])],
        [f"`{DS}.delta_gkm_change_event`", 0, json.dumps([{"n": str(events)}])],
    ]


@pytest.fixture
def fake(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    bq = bin_dir / "bq"
    bq.write_text(FAKE_BQ)
    bq.chmod(bq.stat().st_mode | stat.S_IEXEC)
    return tmp_path


def run(tmp, *args, answers=()):
    result = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, env={
        "PATH": f"{tmp / 'bin'}:/usr/bin:/bin", "FAKE_LOG": str(tmp / "calls.log"),
        "FAKE_BQ_ANSWERS": json.dumps(list(answers))})
    log = tmp / "calls.log"
    return result, log.read_text().splitlines() if log.exists() else []


def test_baseline_prints_the_schema_on_baseline_only(fake):
    result, calls = run(fake, "--baseline", DATE, answers=[pair()])
    assert result.returncode == 0, result.stderr
    assert result.stdout == f"{PREV}\n"
    (call,) = calls
    assert f"`clinvar_ingest.schema_on`(DATE '{DATE}')" in call and "--nouse_cache" in call


@pytest.mark.parametrize("answer", [pair(None), ["prev_release_date", 0, "[]"]])
def test_baseline_of_a_release_without_one_fails(fake, answer):
    result, _ = run(fake, "--baseline", DATE, answers=[answer])
    assert result.returncode == 1 and result.stdout == ""
    assert "has no baseline release" in result.stderr


def test_manifest_and_bundle_share_the_baseline(fake, tmp_path):
    out = tmp_path / "manifest.json"
    result, _ = run(fake, DATE, VERSION, str(out), answers=answers())
    assert result.returncode == 0, result.stderr
    baseline, _ = run(fake, "--baseline", DATE, answers=answers())
    assert json.loads(out.read_text())["baseline_release"] == baseline.stdout.strip() == PREV


def test_change_events_are_counted_as_adds(fake, tmp_path):
    out = tmp_path / "manifest.json"
    result, calls = run(fake, DATE, VERSION, str(out), answers=answers(events=3))
    assert result.returncode == 0, result.stderr
    man = json.loads(out.read_text())
    assert man["sections"]["changeEvent"] == {"added": 3, "updated": 0, "deleted": []}
    assert man["sections"]["scv"] == {"added": 1, "updated": 0, "deleted": ["clinvar.submission:SCV1.1"]}
    assert man["counts"] == {"A": 4, "U": 1, "D": 1}
    (event_call,) = [c for c in calls if "gkm_change_event" in c]
    assert f"`{DS}.delta_gkm_change_event`" in event_call  # this release's events only, as exported


def test_a_release_without_change_events_lists_no_section(fake, tmp_path):
    out = tmp_path / "manifest.json"
    result, _ = run(fake, DATE, VERSION, str(out), answers=answers(events=0))
    assert result.returncode == 0, result.stderr
    assert "changeEvent" not in json.loads(out.read_text())["sections"]


def test_bad_arguments_fail_without_a_query(fake):
    result, calls = run(fake, "--baseline")
    assert result.returncode == 1 and "Usage" in result.stderr and calls == []
