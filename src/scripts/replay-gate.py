#!/usr/bin/env python3
"""The replay gate (run-release.sh step 3): the previous weekly full plus this release's staged delta must replay to
this release's staged weekly full, record for record.

  replay-gate.py --delta D --manifest M --full F --line v1/1.3/ [--base-url URL] [--previous-full P] [--work-dir DIR]

It replays with replay-bundle.py's local mode (the published consumers' code: `replay-bundle.py --full PREVIOUS
--delta MANIFEST DELTA --out OUT`, which also checks the delta's root and chain against the previous full) onto the
previous full: the full of the delta's baseline_release (from the staged manifest). That full is --previous-full when given, otherwise it is read
from the line's index.json at --base-url (the public CDN; read only): the weekly full of that release, or else the
official monthly whose source_release it is (a line's first delta follows its checkpoint monthly). The download is
checked against index.json's sha256, kept in --work-dir while the gate runs, and deleted after (a local copy there
with the right sha256 is used as it is, and kept).

The replayed bundle is compared with the staged full by compare-recoded.py's compare_bundles(), with nothing
removed: every root value (schema_version included), every section, every record as parsed JSON. Byte equality is not
required.

Exit 0: equal. 1: different (the differences are listed), the replay failed, or the listed previous full could not be
downloaded. 2: bad arguments or missing staged files. 3: no previous full is available (index.json can't be read or
lists none for the baseline; the caller skips the gate with a message).
"""
import argparse
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
SKIPPED = 3


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, os.path.join(SCRIPTS, filename))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def fetch_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "clinvar-gkm-replay-gate/1"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def previous_full_entry(index, baseline):
    """The index.json entry of the full of `baseline`: its weekly full, else the official monthly built from it."""
    weekly = [w for w in (index.get("datasets") or {}).get("weekly") or []
              if not w.get("latest") and w.get("release") == baseline]
    if weekly:
        return weekly[0]
    monthlies = list((index.get("datasets") or {}).get("monthly") or [])
    for year in (index.get("archives") or {}).values():
        monthlies += year.get("monthly") or []
    monthly = [m for m in monthlies if not m.get("latest") and m.get("source_release") == baseline]
    return monthly[0] if monthly else None


def download(url, dest, sha256):
    """dest, downloaded from url unless a copy with this sha256 is already there; (path, downloaded?)."""
    if os.path.exists(dest):
        if file_sha256(dest) == sha256:
            log(f"  {os.path.basename(dest)}: local copy, sha256 matches")
            return dest, False
        raise SystemExit(f"ERROR: {dest} exists but its sha256 is not {sha256}; move it away and run again")
    part = dest + ".part"
    log(f"  {os.path.basename(dest)}: downloading {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "clinvar-gkm-replay-gate/1"})
    with urllib.request.urlopen(req, timeout=60) as r, open(part, "wb") as f:
        for chunk in iter(lambda: r.read(1 << 20), b""):
            f.write(chunk)
    got = file_sha256(part)
    if got != sha256:
        os.remove(part)
        raise SystemExit(f"ERROR: {url}: sha256 {got}, index.json says {sha256}")
    os.replace(part, dest)
    return dest, True


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--delta", required=True, help="the staged delta bundle")
    ap.add_argument("--manifest", required=True, help="the staged delta manifest (build-delta-manifest.py)")
    ap.add_argument("--full", required=True, help="the staged weekly full of the same release")
    ap.add_argument("--line", required=True, help="the version line, e.g. v1/1.3/")
    ap.add_argument("--base-url", default="https://data.clinvar-gkm.org", help="the public read URL")
    ap.add_argument("--previous-full", help="the full of the delta's baseline release, if already local")
    ap.add_argument("--work-dir", default=".", help="where the previous full and the replay are written")
    ap.add_argument("--max-keys", type=int, default=10)
    ap.add_argument("--replay-script", default=os.path.join(SCRIPTS, "replay-bundle.py"), help=argparse.SUPPRESS)
    a = ap.parse_args(argv)

    for path in (a.delta, a.manifest, a.full):
        if not os.path.isfile(path):
            log(f"ERROR: {path} is not a file")
            return 2
    with open(a.manifest) as f:
        manifest = json.load(f)
    release, baseline = manifest.get("release"), manifest.get("baseline_release")
    if not baseline:
        log(f"replay gate: the delta of {release} has no baseline_release; no previous full to replay onto")
        return SKIPPED

    line = a.line.rstrip("/") + "/"
    downloaded = None
    if a.previous_full:
        previous = a.previous_full
    else:
        url = a.base_url.rstrip("/")
        try:
            index = fetch_json(f"{url}/{line}index.json")
        except (urllib.error.URLError, OSError, ValueError) as e:
            log(f"replay gate: can't read {url}/{line}index.json ({e}); no previous full")
            return SKIPPED
        entry = previous_full_entry(index, baseline)
        if entry is None or not entry.get("sha256"):
            log(f"replay gate: {line}index.json lists no weekly full of {baseline} and no monthly built from it")
            return SKIPPED
        os.makedirs(a.work_dir, exist_ok=True)
        dest = os.path.join(a.work_dir, os.path.basename(entry["path"]))
        try:
            previous, fetched = download(f"{url}/{entry['path'].lstrip('/')}", dest, entry["sha256"])
        except (urllib.error.URLError, OSError) as e:
            log(f"FAIL: replay gate: can't download the previous full {entry['path']} ({e}). Download it by hand and "
                "pass it with --previous-full (run-release.sh: REPLAY_PREVIOUS_FULL=<path>)")
            return 1
        downloaded = previous if fetched else None
    log(f"replay gate: {os.path.basename(previous)} (full of {baseline}) + {os.path.basename(a.delta)} "
        f"must equal {os.path.basename(a.full)}")

    compare_recoded = load("compare_recoded", "compare-recoded.py")
    out = os.path.join(a.work_dir, f"clinvar-gkm-replayed-{release}.json.gz")
    try:
        t0 = time.time()
        replay = subprocess.run([sys.executable, a.replay_script, "--full", previous, "--delta", a.manifest, a.delta,
                                 "--out", out], stdout=subprocess.DEVNULL)
        if replay.returncode != 0 or not os.path.isfile(out):
            log(f"FAIL: replay gate: {os.path.basename(a.replay_script)} failed (exit {replay.returncode}; see above)")
            return 1
        report = compare_recoded.compare_bundles(out, a.full, max_keys=a.max_keys)
        compare_recoded.print_report(report, "REPLAYED", "STAGED")
        n = compare_recoded.differences(report)
        if n:
            log(f"FAIL: replay gate: the replayed bundle differs from the staged full in {n:,d} place(s)")
            return 1
        records = sum(r["same"] for r in report["sections"].values())
        log(f"PASS: replay gate: {records:,d} records equal ({time.time() - t0:,.0f} s)")
        return 0
    finally:
        for path in (out, out + ".sha256", downloaded):
            if path and os.path.exists(path):
                os.remove(path)


if __name__ == "__main__":
    sys.exit(main())
