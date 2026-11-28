"""replay-bundle.py rebuilds a week's full bundle from a monthly and its deltas, streaming the monthly. These tests
replay a tiny synthetic monthly with two deltas (a delete, an update, a new key, a new section, a key deleted and then
re-added) and check the result record by record, its layout, its sidecar, and the chain rules. The docs publish the
script as an asset; the published copy must be the same file."""

import gzip
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
ROOT = SCRIPTS.parents[1]
spec = importlib.util.spec_from_file_location("replay_bundle", SCRIPTS / "replay-bundle.py")
replay_bundle = importlib.util.module_from_spec(spec)
spec.loader.exec_module(replay_bundle)


def assembled(bundle):
    """The bundle as assemble-gkm-dicts.py writes it: the root's string values one per line, then one compact record
    per line."""
    lines = ["{\n", ",\n".join(f'  "{k}": {json.dumps(v)}' for k, v in bundle.items() if isinstance(v, str))]
    for section, records in bundle.items():
        if isinstance(records, str):
            continue
        body = ",\n".join(
            f"    {json.dumps(k, ensure_ascii=False)}: {json.dumps(r, separators=(',', ':'), sort_keys=True)}"
            for k, r in records.items()
        )
        lines.append(f',\n  "{section}": {{\n' + body + "\n  }")
    return "".join(lines) + "\n}\n"


def write(path, bundle):
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write(assembled(bundle))
    return str(path)


def manifest(release, baseline, deleted):
    return {"release": release, "baseline_release": baseline,
            "sections": {s: {"added": 0, "updated": 0, "deleted": keys} for s, keys in deleted.items()}}


MONTHLY = {
    "schema_version": "1.2.0",
    "gene": {"g1": {"name": "A"}, "g2": {"name": "B"}, "g3": {"name": "C"}},
    "submitter": {"s1": {"name": "Lab 1"}, "s2": {"name": "Lab 2"}},
    "scv": {"scv1": {"v": 1}, "scv2": {"v": 1}, "k\"quoted\\key": {"v": 1}},
}
DELTA1 = {  # update g2, add g4, delete g3 and scv1, add a whole section the monthly lacks
    "schema_version": "1.2.0",
    "gene": {"g2": {"name": "B2"}, "g4": {"name": "D"}},
    "therapy": {"t1": {"name": "drug"}},
}
DELTA2 = {  # re-add the deleted scv1, delete s2 (the last record of its section), update the escaped key
    "schema_version": "1.2.0",
    "scv": {"scv1": {"v": 2}, "k\"quoted\\key": {"v": 2}},
}
EXPECTED = {
    "schema_version": "1.2.0",
    "gene": {"g1": {"name": "A"}, "g2": {"name": "B2"}, "g4": {"name": "D"}},
    "therapy": {"t1": {"name": "drug"}},
    "submitter": {"s1": {"name": "Lab 1"}},
    "scv": {"scv1": {"v": 2}, "scv2": {"v": 1}, "k\"quoted\\key": {"v": 2}},
}


@pytest.fixture
def replayed(tmp_path):
    monthly = write(tmp_path / "monthly.json.gz", MONTHLY)
    d1 = write(tmp_path / "d1.json.gz", DELTA1)
    d2 = write(tmp_path / "d2.json.gz", DELTA2)
    deltas = [
        (manifest("2026-11-08", "2026-10-31", {"gene": ["g3"], "scv": ["scv1"]}), d1),
        (manifest("2026-11-15", "2026-11-08", {"submitter": ["s2"], "scv": []}), d2),
    ]
    out = str(tmp_path / "out.json.gz")
    sha, report = replay_bundle.replay(monthly, deltas, out)
    return out, sha, report


def test_records(replayed):
    out, _, _ = replayed
    with gzip.open(out, "rt", encoding="utf-8") as f:
        assert json.load(f) == EXPECTED


def test_layout_and_order(replayed):
    """The published layout, sections in the assembler's order (the new section in its place), monthly records in
    the monthly's order with new keys after them, readable again by the script's own strict reader."""
    out, _, _ = replayed
    with gzip.open(out, "rt", encoding="utf-8") as f:
        text = f.read()
    assert text == assembled(EXPECTED)
    events = list(replay_bundle.read_bundle(out))
    assert [e[1] for e in events if e[0] == "section"] == ["gene", "therapy", "submitter", "scv"]
    assert [e[1] for e in events if e[0] == "record"][:3] == ["g1", "g2", "g4"]


def test_report_and_sidecar(replayed):
    out, sha, report = replayed
    assert report["gene"] == {"monthly": 3, "replaced": 1, "deleted": 1, "added": 1, "written": 3}
    assert report["therapy"]["added"] == 1
    assert report["submitter"] == {"monthly": 2, "replaced": 0, "deleted": 1, "added": 0, "written": 1}
    assert report["scv"] == {"monthly": 3, "replaced": 2, "deleted": 0, "added": 0, "written": 3}
    assert hashlib.sha256(Path(out).read_bytes()).hexdigest() == sha
    assert Path(out + ".sha256").read_text() == f"{sha}  out.json.gz\n"


def test_deterministic(tmp_path, replayed):
    """The same inputs give the same bytes (no time or file name in the gzip header)."""
    out, sha, _ = replayed
    again = tmp_path / "again"
    again.mkdir()
    monthly = write(again / "monthly.json.gz", MONTHLY)
    deltas = [
        (manifest("2026-11-08", "2026-10-31", {"gene": ["g3"], "scv": ["scv1"]}),
         write(again / "d1.json.gz", DELTA1)),
        (manifest("2026-11-15", "2026-11-08", {"submitter": ["s2"]}), write(again / "d2.json.gz", DELTA2)),
    ]
    assert replay_bundle.replay(monthly, deltas, str(again / "out.json.gz"))[0] == sha


def test_section_emptied_by_deletes_is_omitted(tmp_path):
    monthly = write(tmp_path / "m.json.gz", {"schema_version": "1.2.0", "gene": {"g1": {}}, "scv": {"a": {}}})
    d = write(tmp_path / "d.json.gz", {"schema_version": "1.2.0", "scv": {"b": {}}})
    out = str(tmp_path / "o.json.gz")
    replay_bundle.replay(monthly, [(manifest("2", "1", {"gene": ["g1"]}), d)], out)
    with gzip.open(out, "rt") as f:
        assert json.load(f) == {"schema_version": "1.2.0", "scv": {"a": {}, "b": {}}}


def test_mixed_schema_versions_refused(tmp_path):
    monthly = write(tmp_path / "m.json.gz", {"schema_version": "1.1.0", "gene": {"g1": {}}})
    d = write(tmp_path / "d.json.gz", {"schema_version": "1.2.0", "gene": {"g2": {}}})
    with pytest.raises(replay_bundle.ReplayError, match="schema_version"):
        replay_bundle.replay(monthly, [(manifest("2", "1", {}), d)], str(tmp_path / "o.json.gz"))
    assert not (tmp_path / "o.json.gz").exists() and not (tmp_path / "o.json.gz.part").exists()


def test_other_layout_refused(tmp_path):
    path = tmp_path / "pretty.json.gz"
    with gzip.open(path, "wt") as f:
        json.dump(MONTHLY, f, indent=2)
    with pytest.raises(replay_bundle.ReplayError, match="layout"):
        list(replay_bundle.read_bundle(str(path)))


INDEX = {
    "datasets": {"monthly": [
        {"name": "m10", "release": "2026-10", "source_release": "2026-09-28", "latest": False},
        {"name": "m11", "release": "2026-11", "source_release": "2026-10-31", "latest": False},
        {"name": "latest", "release": "2026-11", "source_release": "2026-10-31", "latest": True},
    ]},
    "deltas": [{"release": r} for r in ("2026-10-04", "2026-10-11", "2026-10-31", "2026-11-08", "2026-11-15")],
}


def test_plan_picks_monthly_and_chain():
    base, chain = replay_bundle.plan(INDEX, "2026-10-11")
    assert base["name"] == "m10" and [d["release"] for d in chain] == ["2026-10-04", "2026-10-11"]
    base, chain = replay_bundle.plan(INDEX, "2026-11-15")
    assert base["name"] == "m11" and [d["release"] for d in chain] == ["2026-11-08", "2026-11-15"]
    base, chain = replay_bundle.plan(INDEX, "2026-10-31")
    assert base["name"] == "m11" and chain == []


def test_plan_refuses_unknown_release():
    with pytest.raises(replay_bundle.ReplayError, match="not a release"):
        replay_bundle.plan(INDEX, "2026-11-10")
    with pytest.raises(replay_bundle.ReplayError, match="no monthly"):
        replay_bundle.plan(INDEX, "2026-09-01")


def test_docs_asset_is_the_script():
    """The docs publish the script at assets/scripts/replay-bundle.py; it must be this file, byte for byte."""
    asset = ROOT / "docs" / "assets" / "scripts" / "replay-bundle.py"
    assert asset.read_bytes() == (SCRIPTS / "replay-bundle.py").read_bytes(), (
        "docs/assets/scripts/replay-bundle.py differs from src/scripts/replay-bundle.py; copy it again")


# --- 1.3.0: the release, line and kind in the root, and the changeEvent section -----------------------------------

ROOT13 = {"schema_version": "1.3.0", "line": "v1/1.3"}


def full13(release, **sections):
    return {**ROOT13, "release": release, "kind": "full", **sections}


def delta13(release, baseline, **sections):
    return {**ROOT13, "release": release, "kind": "delta", "baseline_release": baseline, **sections}


def event(release, key, kind="added"):
    return {f"{release}/scv/{key}": {"release": release, "event": kind, "key": key, "section": "scv"}}


def test_full_plus_delta_with_change_events_is_the_next_full(tmp_path):
    """full(N) + delta(N+1) = full(N+1): the root takes the delta's release and stays a full, with no
    baseline_release; the delta's change events join the full's, and the section is written last."""
    base = write(tmp_path / "f.json.gz", full13(
        "2026-12-06", gene={"g1": {"name": "A"}}, scv={"scv1.1": {"v": 1}},
        changeEvent=event("2026-12-06", "scv1.1")))
    d = write(tmp_path / "d.json.gz", delta13(
        "2026-12-13", "2026-12-06", scv={"scv1.2": {"v": 2}},
        changeEvent=event("2026-12-13", "scv1.2", "versioned")))
    out = str(tmp_path / "o.json.gz")
    replay_bundle.replay(base, [(manifest("2026-12-13", "2026-12-06", {"scv": ["scv1.1"]}), d)], out)
    expected = full13("2026-12-13", gene={"g1": {"name": "A"}}, scv={"scv1.2": {"v": 2}},
                      changeEvent={**event("2026-12-06", "scv1.1"), **event("2026-12-13", "scv1.2", "versioned")})
    with gzip.open(out, "rt", encoding="utf-8") as f:
        text = f.read()
    assert text == assembled({k: expected[k] for k in ("schema_version", "release", "line", "kind", "gene", "scv",
                                                        "changeEvent")})
    assert text.startswith('{\n  "schema_version": "1.3.0",\n  "release": "2026-12-13",\n  "line": "v1/1.3",\n'
                           '  "kind": "full",\n  "gene": {\n')


def test_a_checkpoint_full_gets_its_first_change_events_last(tmp_path):
    """The line's checkpoint full has no changeEvent section; the first delta's events become the last section."""
    base = write(tmp_path / "f.json.gz", full13("2026-11-29", scv={"a.1": {}}))
    d1 = write(tmp_path / "d1.json.gz", delta13("2026-12-06", "2026-11-29", rcv={"r.1": {}},
                                                changeEvent=event("2026-12-06", "r.1")))
    d2 = write(tmp_path / "d2.json.gz", delta13("2026-12-13", "2026-12-06", scv={"b.1": {}},
                                                changeEvent=event("2026-12-13", "b.1")))
    out = str(tmp_path / "o.json.gz")
    replay_bundle.replay(base, [(manifest("2026-12-06", "2026-11-29", {}), d1),
                                (manifest("2026-12-13", "2026-12-06", {}), d2)], out)
    events = list(replay_bundle.read_bundle(out))
    assert [e[1] for e in events if e[0] == "section"] == ["scv", "rcv", "changeEvent"]
    root = events[0][1]
    assert events[0][0] == "root" and list(root) == ["schema_version", "release", "line", "kind"]
    assert replay_bundle.root_value(root, "release") == "2026-12-13"
    with gzip.open(out, "rt") as f:
        assert set(json.load(f)["changeEvent"]) == {"2026-12-06/scv/r.1", "2026-12-13/scv/b.1"}


def test_a_root_value_the_script_does_not_know_is_kept_from_the_full(tmp_path):
    base = write(tmp_path / "f.json.gz", {**full13("2026-11-29"), "note": "from the full", "scv": {"a": {}}})
    d = write(tmp_path / "d.json.gz", {**delta13("2026-12-06", "2026-11-29"), "note": "from the delta",
                                       "scv": {"b": {}}})
    out = str(tmp_path / "o.json.gz")
    replay_bundle.replay(base, [(manifest("2026-12-06", "2026-11-29", {}), d)], out)
    with gzip.open(out, "rt") as f:
        text = f.read()
    assert '  "kind": "full",\n  "note": "from the full",\n  "scv": {\n' in text
    assert json.loads(text)["release"] == "2026-12-06"


@pytest.mark.parametrize("deltas, match", [
    ([("2026-12-06", "2026-11-22")], "broken chain"),                       # not the full's release
    ([("2026-12-06", "2026-11-29"), ("2026-12-13", "2026-11-29")], "broken chain"),  # not the previous delta's
])
def test_a_delta_must_build_on_the_release_before_it(tmp_path, deltas, match):
    base = write(tmp_path / "f.json.gz", full13("2026-11-29", scv={"a": {}}))
    chain = []
    for i, (release, baseline) in enumerate(deltas):
        path = write(tmp_path / f"d{i}.json.gz", delta13(release, baseline, scv={f"k{i}": {}}))
        chain.append(({"release": release, "sections": {}}, path))  # a manifest that names no baseline
    with pytest.raises(replay_bundle.ReplayError, match=match):
        replay_bundle.replay(base, chain, str(tmp_path / "o.json.gz"))
    assert not (tmp_path / "o.json.gz").exists() and not (tmp_path / "o.json.gz.part").exists()


def test_a_delta_root_must_match_its_manifest(tmp_path):
    base = write(tmp_path / "f.json.gz", full13("2026-11-29", scv={"a": {}}))
    d = write(tmp_path / "d.json.gz", delta13("2026-12-06", "2026-11-29", scv={"b": {}}))
    with pytest.raises(replay_bundle.ReplayError, match="its manifest 2026-12-07"):
        replay_bundle.replay(base, [(manifest("2026-12-07", "2026-11-29", {}), d)], str(tmp_path / "o.json.gz"))
    with pytest.raises(replay_bundle.ReplayError, match="baseline_release 2026-11-29, its manifest 2026-11-28"):
        replay_bundle.replay(base, [(manifest("2026-12-06", "2026-11-28", {}), d)], str(tmp_path / "o.json.gz"))


def test_kinds_are_checked(tmp_path):
    full = write(tmp_path / "f.json.gz", full13("2026-11-29", scv={"a": {}}))
    delta = write(tmp_path / "d.json.gz", delta13("2026-12-06", "2026-11-29", scv={"b": {}}))
    m = manifest("2026-12-06", "2026-11-29", {})
    with pytest.raises(replay_bundle.ReplayError, match="is a delta bundle"):
        replay_bundle.replay(delta, [(m, delta)], str(tmp_path / "o.json.gz"))
    other = write(tmp_path / "f2.json.gz", full13("2026-12-06", scv={"b": {}}))
    with pytest.raises(replay_bundle.ReplayError, match="is a full bundle"):
        replay_bundle.replay(full, [(m, other)], str(tmp_path / "o.json.gz"))


def test_a_delta_of_another_layout_is_refused(tmp_path):
    """A 1.3 full and a delta whose root carries no release (or the reverse) are not of one line."""
    full = write(tmp_path / "f.json.gz", {**full13("2026-11-29"), "schema_version": "1.2.0", "scv": {"a": {}}})
    old = write(tmp_path / "d.json.gz", {"schema_version": "1.2.0", "scv": {"b": {}}})
    with pytest.raises(replay_bundle.ReplayError, match="one line"):
        replay_bundle.replay(full, [(manifest("2026-12-06", "2026-11-29", {}), old)], str(tmp_path / "o.json.gz"))


@pytest.mark.parametrize("text, match", [
    ('{\n  "schema_version": "1.3.0",\n  "scv": {\n    "a": {}\n  },\n  "release": "2026-11-29"\n}\n', "unexpected line"),
    ('{\n  "schema_version": "1.3.0",\n  "kind": "full",\n  "kind": "full",\n  "scv": {\n    "a": {}\n  }\n}\n',
     "kind twice"),
    ('{\n  "schema_version": "1.3.0",\n  "count": 3,\n  "scv": {\n    "a": {}\n  }\n}\n', "unexpected line"),
])
def test_root_values_only_before_the_sections_once_and_as_strings(tmp_path, text, match):
    path = tmp_path / "b.json.gz"
    with gzip.open(path, "wt") as f:
        f.write(text)
    with pytest.raises(replay_bundle.ReplayError, match=match):
        list(replay_bundle.read_bundle(str(path)))


def test_local_files(tmp_path, capsys):
    """--full and --delta replay local files (the release gate), checking each delta's manifest and sha256."""
    full = write(tmp_path / "f.json.gz", full13("2026-11-29", scv={"a": {}}))
    delta = write(tmp_path / "d.json.gz", delta13("2026-12-06", "2026-11-29", scv={"b": {}}))
    man = tmp_path / "d.manifest.json"
    man.write_text(json.dumps({**manifest("2026-12-06", "2026-11-29", {"scv": ["a"]}),
                               "sha256": hashlib.sha256(Path(delta).read_bytes()).hexdigest()}))
    out = tmp_path / "o.json.gz"
    assert replay_bundle.main(["--full", full, "--delta", str(man), delta, "--out", str(out)]) == 0
    with gzip.open(out, "rt") as f:
        assert json.load(f) == {**full13("2026-12-06"), "scv": {"b": {}}}
    man.write_text(json.dumps({**manifest("2026-12-06", "2026-11-29", {}), "sha256": "0" * 64}))
    assert replay_bundle.main(["--full", full, "--delta", str(man), delta, "--out", str(out)]) == 1
    assert "sha256" in capsys.readouterr().err
    man.write_text(json.dumps(manifest("2026-12-06", "2026-11-22", {})))
    assert replay_bundle.main(["--full", full, "--delta", str(man), delta, "--out", str(out)]) == 1
    assert "broken chain" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        replay_bundle.main(["--full", full, "--out", str(out)])  # no --delta
