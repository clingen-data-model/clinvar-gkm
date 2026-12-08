"""The replay gate (run-release.sh step 3, shared contract C4): the previous weekly full plus the staged delta must
replay (replay-bundle.py's local mode) to the staged weekly full, record for record. replay-gate.py finds the previous
full in the line's index.json (read only; here a file:// URL), checks its sha256 and deletes it after; run-release.sh
runs the gate after both --no-upload builds and before anything on R2 changes, and skips it, with a message, on a
line's checkpoint and when no previous full is available."""

import gzip
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
GATE = SCRIPTS / "replay-gate.py"
PREV, DATE, LINE = "2026-11-29", "2026-12-06", "v1/1.3/"


def assembled(bundle):
    lines = ["{\n"] + [f"  {json.dumps(k)}: {json.dumps(v)},\n" for k, v in bundle.items() if isinstance(v, str)]
    sections = [(k, v) for k, v in bundle.items() if not isinstance(v, str)]
    for i, (section, records) in enumerate(sections):
        body = ",\n".join(f"    {json.dumps(k)}: {json.dumps(r, separators=(',', ':'), sort_keys=True)}"
                          for k, r in records.items())
        lines.append(f'  "{section}": {{\n' + body + "\n  }" + ("," if i < len(sections) - 1 else "") + "\n")
    return "".join(lines) + "}\n"


def write(path, bundle):
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write(assembled(bundle))
    return path


def root(release, kind, baseline=None):
    r = {"schema_version": "1.3.0", "release": release, "line": "v1/1.3", "kind": kind}
    if baseline:
        r["baseline_release"] = baseline
    return r


EVENT = {"event": "updated", "release": DATE, "baseline_release": PREV, "section": "scv", "stable_id": "SCV1",
         "key": "clinvar.submission:SCV1.1", "previous_key": "clinvar.submission:SCV1.1", "version": 1,
         "previous_version": 1}
PREVIOUS = {**root(PREV, "full"), "gene": {"g1": {"name": "A"}, "g2": {"name": "B"}},
            "scv": {"clinvar.submission:SCV1.1": {"v": 1}, "clinvar.submission:SCV2.1": {"v": 1}}}
DELTA = {**root(DATE, "delta", PREV), "scv": {"clinvar.submission:SCV1.1": {"v": 2}},
         "changeEvent": {f"{DATE}/scv/clinvar.submission:SCV1.1": EVENT}}
MANIFEST = {"release": DATE, "baseline_release": PREV, "compare_release": DATE,
            "sections": {"gene": {"added": 0, "updated": 0, "deleted": ["g2"]},
                         "scv": {"added": 0, "updated": 1, "deleted": []},
                         "changeEvent": {"added": 1, "updated": 0, "deleted": []}}}
FULL = {**root(DATE, "full"), "gene": {"g1": {"name": "A"}},
        "scv": {"clinvar.submission:SCV2.1": {"v": 1}, "clinvar.submission:SCV1.1": {"v": 2}},
        "changeEvent": {f"{DATE}/scv/clinvar.submission:SCV1.1": EVENT}}


@pytest.fixture
def staged(tmp_path):
    stage = tmp_path / "stage"
    stage.mkdir()
    write(stage / f"clinvar-gkm-delta-{DATE}.json.gz", DELTA)
    (stage / f"clinvar-gkm-delta-{DATE}-manifest.json").write_text(json.dumps(MANIFEST))
    write(stage / f"clinvar-gkm-{DATE}.json.gz", FULL)
    return stage


def published(tmp_path, bundle=PREVIOUS, weekly=True):
    """A line on a file:// 'CDN': index.json listing the previous full (a weekly full, or a monthly built from it)."""
    cdn = tmp_path / "cdn"
    name = f"clinvar-gkm_{PREV[:7]}{PREV[8:]}.json.gz" if weekly else "clinvar-gkm_2026-12.json.gz"
    rel = f"{LINE}weekly/{name}" if weekly else f"{LINE}{name}"
    (cdn / rel).parent.mkdir(parents=True, exist_ok=True)
    write(cdn / rel, bundle)
    sha = hashlib.sha256((cdn / rel).read_bytes()).hexdigest()
    entry = {"name": name, "path": rel, "sha256": sha}
    datasets = ({"weekly": [{**entry, "release": PREV, "latest": False}], "monthly": []} if weekly else
                {"weekly": [], "monthly": [{**entry, "release": "2026-12", "source_release": PREV, "latest": False}]})
    (cdn / LINE / "index.json").write_text(json.dumps({"datasets": datasets, "deltas": []}))
    return f"file://{cdn}"


def gate(stage, *args):
    result = subprocess.run(
        [sys.executable, str(GATE), "--delta", str(stage / f"clinvar-gkm-delta-{DATE}.json.gz"),
         "--manifest", str(stage / f"clinvar-gkm-delta-{DATE}-manifest.json"),
         "--full", str(stage / f"clinvar-gkm-{DATE}.json.gz"), "--line", LINE, "--work-dir", str(stage), *args],
        capture_output=True, text=True)
    return result.returncode, result.stdout + result.stderr


def test_previous_full_plus_delta_equals_the_staged_full(tmp_path, staged):
    code, out = gate(staged, "--base-url", published(tmp_path))
    assert code == 0, out
    assert "PASS: replay gate: 4 records equal" in out
    # the downloaded previous full and the replay are deleted; the staged bundles are kept
    assert sorted(p.name for p in staged.iterdir()) == sorted(
        [f"clinvar-gkm-delta-{DATE}.json.gz", f"clinvar-gkm-delta-{DATE}-manifest.json", f"clinvar-gkm-{DATE}.json.gz"])


def test_a_line_s_first_delta_replays_onto_its_checkpoint_monthly(tmp_path, staged):
    code, out = gate(staged, "--base-url", published(tmp_path, weekly=False))
    assert code == 0, out
    assert "clinvar-gkm_2026-12.json.gz (full of 2026-11-29)" in out


def test_a_staged_full_that_differs_from_the_replay_fails(tmp_path, staged):
    full = json.loads(json.dumps(FULL))
    full["gene"]["g2"] = {"name": "B"}           # a delete the delta missed (the P2 bug)
    full["scv"]["clinvar.submission:SCV2.1"] = {"v": 9}
    write(staged / f"clinvar-gkm-{DATE}.json.gz", full)
    code, out = gate(staged, "--base-url", published(tmp_path))
    assert code == 1
    assert "only in STAGED: g2" in out and "differ: clinvar.submission:SCV2.1" in out
    assert "FAIL: replay gate: the replayed bundle differs from the staged full in 2 place(s)" in out


def test_a_local_previous_full_is_used_and_kept(tmp_path, staged):
    local = write(tmp_path / "previous.json.gz", PREVIOUS)
    code, out = gate(staged, "--previous-full", str(local), "--base-url", "file:///nonexistent")
    assert code == 0, out
    assert local.exists()


def test_a_wrong_sha256_fails(tmp_path, staged):
    url = published(tmp_path)
    index = Path(url[len("file://"):]) / LINE / "index.json"
    data = json.loads(index.read_text())
    data["datasets"]["weekly"][0]["sha256"] = "0" * 64
    index.write_text(json.dumps(data))
    code, out = gate(staged, "--base-url", url)
    assert code == 1 and "sha256" in out


def test_no_previous_full_is_a_skip(tmp_path, staged):
    url = published(tmp_path)
    index = Path(url[len("file://"):]) / LINE / "index.json"
    index.write_text(json.dumps({"datasets": {"weekly": [], "monthly": []}, "deltas": []}))
    code, out = gate(staged, "--base-url", url)
    assert code == 3 and "lists no weekly full of 2026-11-29" in out
    code, out = gate(staged, "--base-url", f"file://{tmp_path}/missing")
    assert code == 3 and "can't read" in out


def test_a_failed_replay_fails(tmp_path, staged):
    fake = tmp_path / "replay-bundle.py"
    fake.write_text("import sys\nprint('error: broken chain', file=sys.stderr)\nsys.exit(1)\n")
    code, out = gate(staged, "--base-url", published(tmp_path), "--replay-script", str(fake))
    assert code == 1 and "replay-bundle.py failed (exit 1" in out and "broken chain" in out


def test_the_replay_is_called_in_local_mode(tmp_path, staged):
    """Stubbed: the gate calls replay-bundle.py --full PREVIOUS --delta MANIFEST DELTA --out OUT, then compares OUT."""
    fake = tmp_path / "replay-bundle.py"
    fake.write_text(
        "import shutil, sys, json\n"
        f"open({str(tmp_path / 'argv.json')!r}, 'w').write(json.dumps(sys.argv[1:]))\n"
        f"shutil.copy({str(staged / f'clinvar-gkm-{DATE}.json.gz')!r}, sys.argv[sys.argv.index('--out') + 1])\n")
    code, out = gate(staged, "--base-url", published(tmp_path), "--replay-script", str(fake))
    assert code == 0, out
    argv = json.loads((tmp_path / "argv.json").read_text())
    assert argv[0] == "--full" and argv[1].endswith(f"clinvar-gkm_{PREV[:7]}{PREV[8:]}.json.gz")
    assert argv[2:5] == ["--delta", str(staged / f"clinvar-gkm-delta-{DATE}-manifest.json"),
                         str(staged / f"clinvar-gkm-delta-{DATE}.json.gz")]
    assert argv[5] == "--out"


def test_1_2_layout_bundles_still_replay_and_compare(tmp_path, staged):
    def old(bundle):
        return {"schema_version": "1.2.0", **{k: v for k, v in bundle.items() if not isinstance(v, str)}}
    write(staged / f"clinvar-gkm-delta-{DATE}.json.gz", old(DELTA))
    write(staged / f"clinvar-gkm-{DATE}.json.gz", old(FULL))
    code, out = gate(staged, "--base-url", published(tmp_path, old(PREVIOUS)))
    assert code == 0, out


# --- run-release.sh step 3 ----------------------------------------------------------------------------------------

R2_COMMON = """
R2_PUBLIC_URL=https://example.invalid
R2_BUCKET=clinvar-gkm
log() { echo "$*" >> "${CALLS}"; }
r2_listing() { : > "$2"; }
r2_layout() { case "$1" in line-state) echo "${FAKE_LINE_STATE:-started}" ;; *) echo ;; esac; }
aws_r2() { :; }
r2_size() { :; }
"""
FAKE_PYTHON3 = """#!/bin/sh
[ "$1 $2" = "-c import orjson" ] && exit 0
exec /usr/bin/python3 "$@"
"""
# Answers bq-common.sh's release_dataset_id lookup (clinvar_ingest.schema_on).
FAKE_BQ = """#!/bin/sh
case " $* " in *schema_on*) printf 'schema_name\\nclinvar_2026_12_06_v2_7_1\\n' ;; esac
"""


@pytest.fixture
def release(tmp_path):
    scripts = tmp_path / "repo/src/scripts"
    scripts.mkdir(parents=True)
    shutil.copy(SCRIPTS / "run-release.sh", scripts / "run-release.sh")
    shutil.copy(SCRIPTS / "bq-common.sh", scripts / "bq-common.sh")
    (scripts / "r2-common.sh").write_text(R2_COMMON)
    calls = tmp_path / "calls"
    stub = '#!/bin/sh\necho "$(basename "$0") $*" >> "${CALLS}"\n'
    for name in ("release-gkm-delta.sh", "release-gkm.sh", "r2-rollover.sh", "check-scv-codings.sh",
                 "validate-bundle.sh", "upload-gkm-to-r2.sh"):
        (scripts / name).write_text(stub)
        (scripts / name).chmod(0o755)
    (scripts / "replay-gate.py").write_text(
        "import os, sys\nopen(os.environ['CALLS'], 'a').write('replay-gate.py ' + ' '.join(sys.argv[1:]) + '\\n')\n"
        "sys.exit(int(os.environ.get('FAKE_GATE_RC', '0')))\n")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, text in (("python3", FAKE_PYTHON3), ("bq", FAKE_BQ)):
        (bin_dir / name).write_text(text)
        (bin_dir / name).chmod((bin_dir / name).stat().st_mode | stat.S_IEXEC)

    def run(*args, **env):
        if calls.exists():
            calls.unlink()
        result = subprocess.run(
            ["/bin/bash", str(scripts / "run-release.sh"), DATE, "--start-step", "3", "--skip-parquet", *args],
            capture_output=True, text=True,
            env={"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(tmp_path), "CALLS": str(calls),
                 "R2_LINE": LINE, "STAGE_DIR": str(tmp_path / "stage"), **env})
        lines = calls.read_text().splitlines() if calls.exists() else []
        return result.returncode, result.stdout + result.stderr, [c.split()[0] for c in lines], lines

    return run


def test_the_gate_runs_after_both_builds_and_before_r2_changes(release, tmp_path):
    code, out, names, lines = release()
    assert code == 0, out
    i = names.index("replay-gate.py")
    assert names[i - 2:i] == ["release-gkm-delta.sh", "release-gkm.sh"]
    assert "--no-upload" in lines[i - 2] and "--no-upload" in lines[i - 1]
    assert names[i + 1] == "r2-rollover.sh"
    stage = tmp_path / "stage"
    assert (f"--delta {stage}/clinvar-gkm-delta-{DATE}.json.gz --manifest {stage}/clinvar-gkm-delta-{DATE}-manifest.json "
            f"--full {stage}/clinvar-gkm-{DATE}.json.gz --line {LINE} --base-url https://example.invalid "
            f"--work-dir {stage}") in lines[i]


def test_a_failed_gate_stops_the_release_before_r2_changes(release):
    code, out, names, _ = release(FAKE_GATE_RC="1")
    assert code == 1 and "the replay gate failed" in out
    assert names[-1] == "replay-gate.py" and "r2-rollover.sh" not in names


def test_no_previous_full_skips_the_gate_with_a_message(release):
    code, out, names, _ = release(FAKE_GATE_RC="3")
    assert code == 0 and "replay gate: SKIPPED" in out
    assert "r2-rollover.sh" in names


def test_a_local_previous_full_is_passed_on(release):
    code, out, _, lines = release(REPLAY_PREVIOUS_FULL="/data/prev.json.gz")
    assert code == 0, out
    assert any(line.startswith("replay-gate.py") and line.endswith("--previous-full /data/prev.json.gz")
               for line in lines)


def test_dry_run_only_prints_the_gate(release):
    code, out, names, _ = release("--dry-run")
    assert code == 0, out
    assert "[dry-run] replay-gate.py --delta" in out and "replay-gate.py" not in names


def test_a_line_checkpoint_skips_the_gate(release):
    code, out, names, _ = release("--bootstrap-monthly=2026-12", FAKE_LINE_STATE="empty")
    # bootstrap_line then stops at ClinVar's index (no network here); the gate never runs
    assert "replay-gate.py" not in names
    assert "release-gkm-delta.sh" not in names
