"""docs/assets/scripts/keep-current.py keeps a local copy current by applying the weekly deltas. From 1.3.0 a bundle's
root also holds its release, line and kind: init and update check them, the copy's root advances with each delta, and
`verify` hashes it as the published Parquet does. Bundles from before 1.3.0 keep working."""

import argparse
import gzip
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from published_scripts import HAVE_DUCKDB, Host, gz, load  # noqa: E402

kc = load("keep-current")
needs_duckdb = pytest.mark.skipif(not HAVE_DUCKDB, reason="needs the duckdb package")

ROOT13 = {"schema_version": "1.3.0", "line": "v1/1.3"}
FULL = {**ROOT13, "release": "2026-11-29", "kind": "full", "gene": {"g1": {"n": 1}}, "scv": {"s.1": {"v": 1}}}
D1 = {**ROOT13, "release": "2026-12-06", "kind": "delta", "baseline_release": "2026-11-29",
      "scv": {"s.2": {"v": 2}}, "changeEvent": {"2026-12-06/scv/s.2": {"event": "versioned"}}}
D2 = {**ROOT13, "release": "2026-12-13", "kind": "delta", "baseline_release": "2026-12-06",
      "gene": {"g2": {"n": 2}}, "changeEvent": {"2026-12-13/scv/x.1": {"event": "added"}}}


def write(path, bundle):
    path.write_bytes(gz(bundle))
    return str(path)


# --- reading the layout (no database) -----------------------------------------------------------------------------

def test_the_root_comes_first_with_every_value(tmp_path):
    events = list(kc.read_bundle(write(tmp_path / "d.json.gz", {**D1, "extra": "kept"})))
    assert events[0] == ("root", {"schema_version": "1.3.0", "line": "v1/1.3", "release": "2026-12-06",
                                  "kind": "delta", "baseline_release": "2026-11-29", "extra": "kept"})
    assert [e[1] for e in events[1:]] == ["scv", "changeEvent"]
    assert kc.read_root(write(tmp_path / "old.json.gz", {"schema_version": "1.2.0", "gene": {"g": {}}})) == \
        {"schema_version": "1.2.0"}


@pytest.mark.parametrize("text", [
    '{\n  "schema_version": "1.3.0",\n  "gene": {\n    "g": {}\n  },\n  "release": "2026-11-29"\n}\n',
    '{\n  "schema_version": "1.3.0",\n  "kind": "full",\n  "kind": "delta",\n  "gene": {\n    "g": {}\n  }\n}\n',
    '{\n  "schema_version": "1.3.0",\n  "count": 3,\n  "gene": {\n    "g": {}\n  }\n}\n',
])
def test_other_root_lines_stop_it(tmp_path, text):
    path = tmp_path / "b.json.gz"
    path.write_bytes(gzip.compress(text.encode()))
    with pytest.raises(ValueError, match="layout"):
        list(kc.read_bundle(str(path)))


def test_the_root_advances_with_a_delta():
    kept = {"schema_version": "1.3.0", "release": "2026-11-29", "line": "v1/1.3", "kind": "full", "extra": "x"}
    delta = {**kept, "release": "2026-12-06", "kind": "delta", "baseline_release": "2026-11-29", "extra": "y"}
    assert kc.advance_root(kept, delta) == {**kept, "release": "2026-12-06"}
    assert kc.advance_root({"schema_version": "1.2.0"}, {"schema_version": "1.2.0"}) == {"schema_version": "1.2.0"}


@pytest.mark.parametrize("delta, match", [
    ({"kind": "full", "release": "2026-12-06", "line": "v1/1.3"}, "kind full"),
    ({"kind": "delta", "release": "2026-12-07", "line": "v1/1.3", "baseline_release": "2026-11-29"}, "says release"),
    ({"kind": "delta", "release": "2026-12-06", "line": "v1/1.3", "baseline_release": "2026-11-22"}, "broken chain"),
    ({"kind": "delta", "release": "2026-12-06", "line": "v1/1.4", "baseline_release": "2026-11-29"}, "of line"),
    ({}, "start a new copy"),  # a delta without the 1.3.0 root values, for a copy that has them
])
def test_a_delta_root_is_checked_against_the_copy(delta, match):
    kept = {"release": "2026-11-29", "line": "v1/1.3", "kind": "full"}
    with pytest.raises(kc.Refused, match=match):
        kc.check_delta_root(delta, "2026-12-06", "2026-11-29", "v1/1.3", kept)


# --- the copy ------------------------------------------------------------------------------------------------------

def publish(monkeypatch, line, schema_version, full, deltas):
    host = Host()
    host.put("index.json", {"current": line, "versions": {"x": {"line": line, "status": "current"}}})
    host.line(line, schema_version, [(full.get("release", "2026-11-29"), full)], deltas)
    monkeypatch.setattr(kc, "fetch", host.fetch)
    return host


def args(tmp_path, **kw):
    return argparse.Namespace(db=str(tmp_path / "copy.duckdb"), cache=str(tmp_path / "cache"), line=None, **kw)


def records(con):
    out = {}
    for section, key, text in con.execute("SELECT section, key, json FROM records").fetchall():
        out.setdefault(section, {})[key] = json.loads(text)
    return out


@needs_duckdb
def test_init_and_update_a_1_3_copy(tmp_path, monkeypatch):
    """init from the line's checkpoint full, then two deltas: the copy holds the next full's records, its root
    advances to the last delta's release, and its records sha256 is that of the full the deltas build."""
    monkeypatch.setattr(kc, "ProcessPoolExecutor", ThreadPoolExecutor)  # worker processes can't import the module
    host = publish(monkeypatch, "v1/1.3", "1.3.0", FULL,
                   [("2026-12-06", "2026-11-29", D1, {"scv": ["s.1"]}), ("2026-12-13", "2026-12-06", D2, {})])
    full = tmp_path / "full.json.gz"
    full.write_bytes(host.files["v1/1.3/monthly/2026-11-29.json.gz"])
    a = args(tmp_path, full=str(full))
    con = kc.connect(a.db)
    kc.cmd_init(con, a)
    assert kc.get_state(con)["root"] == {k: v for k, v in FULL.items() if isinstance(v, str)}
    kc.cmd_update(con, a)
    state = kc.get_state(con)
    want_root = {**ROOT13, "release": "2026-12-13", "kind": "full"}
    assert state["last_release"] == "2026-12-13" and state["root"] == want_root
    expected = {"gene": {"g1": {"n": 1}, "g2": {"n": 2}}, "scv": {"s.2": {"v": 2}},
                "changeEvent": {**D1["changeEvent"], **D2["changeEvent"]}}
    assert records(con) == expected

    other = kc.connect(str(tmp_path / "direct.duckdb"))  # the next full itself, loaded directly
    root = kc.load_bundle(other, "records", write(tmp_path / "next.json.gz", {**want_root, **expected}))
    assert root == want_root
    assert kc.records_sha256(con, state["root"]) == kc.records_sha256(other, root)
    assert kc.records_sha256(con, state["root"]) != kc.records_sha256(con, {"schema_version": "1.3.0"})


@needs_duckdb
def test_a_delta_that_does_not_build_on_the_copy_is_refused(tmp_path, monkeypatch):
    """The manifest chain is whole, but the bundle's own root names another baseline: nothing is applied."""
    host = publish(monkeypatch, "v1/1.3", "1.3.0", FULL,
                   [("2026-12-06", "2026-11-29", {**D1, "baseline_release": "2026-11-22"}, {})])
    full = tmp_path / "full.json.gz"
    full.write_bytes(host.files["v1/1.3/monthly/2026-11-29.json.gz"])
    a = args(tmp_path, full=str(full))
    con = kc.connect(a.db)
    kc.cmd_init(con, a)
    with pytest.raises(kc.Refused, match="broken chain"):
        kc.cmd_update(con, a)
    assert kc.get_state(con)["last_release"] == "2026-11-29" and "changeEvent" not in records(con)


@needs_duckdb
def test_init_refuses_a_delta(tmp_path, monkeypatch):
    publish(monkeypatch, "v1/1.3", "1.3.0", FULL, [])
    a = args(tmp_path, full=write(tmp_path / "d.json.gz", D1))
    with pytest.raises(kc.Refused, match="is a delta bundle"):
        kc.cmd_init(kc.connect(a.db), a)


@needs_duckdb
def test_a_1_2_copy_still_works(tmp_path, monkeypatch):
    full = {"schema_version": "1.2.0", "gene": {"g1": {}}}
    host = publish(monkeypatch, "v1/1.2", "1.2.0", full,
                   [("2026-12-06", "2026-11-29", {"schema_version": "1.2.0", "gene": {"g2": {}}}, {})])
    path = tmp_path / "full.json.gz"
    path.write_bytes(host.files["v1/1.2/monthly/2026-11-29.json.gz"])
    a = args(tmp_path, full=str(path))
    con = kc.connect(a.db)
    kc.cmd_init(con, a)
    kc.cmd_update(con, a)
    state = kc.get_state(con)
    assert state["last_release"] == "2026-12-06" and state["root"] == {"schema_version": "1.2.0"}
    assert records(con) == {"gene": {"g1": {}, "g2": {}}}


@needs_duckdb
def test_a_copy_made_before_1_3_gets_a_root_column(tmp_path):
    import duckdb
    db = str(tmp_path / "old.duckdb")
    con = duckdb.connect(db)
    con.execute("CREATE TABLE state (last_release VARCHAR, line VARCHAR, schema_version VARCHAR, base VARCHAR,"
                " updated_at VARCHAR)")
    con.execute("INSERT INTO state VALUES ('2026-11-22', 'v1/1.2', '1.2.0', 'm', 't')")
    con.close()
    state = kc.get_state(kc.connect(db))
    assert state["last_release"] == "2026-11-22" and state["root"] == {"schema_version": "1.2.0"}


# --- Parquet tables -----------------------------------------------------------------------------------------------

def parquet(db, path, rows, columns):
    db.execute(f"CREATE OR REPLACE TEMP TABLE t ({', '.join(f'{c} VARCHAR' for c in columns)})")
    if rows:
        db.executemany(f"INSERT INTO t VALUES ({', '.join('?' for _ in columns)})", rows)
    db.execute(f"COPY t TO '{path}' (FORMAT parquet)")


@needs_duckdb
def test_parquet_root_values_advance_and_are_checked(tmp_path):
    import duckdb
    db = duckdb.connect()
    base, built = tmp_path / "base", tmp_path / "built"
    base.mkdir()
    built.mkdir()
    kept = [("kind", '"full"'), ("line", '"v1/1.3"'), ("release", '"2026-11-29"')]
    parquet(db, base / "root_values.parquet", kept, ("name", "value"))
    parquet(db, base / "scv.parquet", [("s.1", "a"), ("s.3", "c")], ("id", "x"))
    parquet(db, built / "root_values.parquet", [("baseline_release", '"2026-11-29"'), ("kind", '"delta"'),
                                                 ("line", '"v1/1.3"'), ("release", '"2026-12-06"')], ("name", "value"))
    parquet(db, built / "scv.parquet", [("s.2", "b")], ("id", "x"))
    manifest = {"release": "2026-12-06", "sections": {"scv": {"deleted": ["s.1"]}}}
    kc.merge_tables(str(base), str(built), manifest, str(tmp_path / "out"), "2026-11-29", "v1/1.3")
    out = tmp_path / "out"
    assert db.execute(f"SELECT * FROM read_parquet('{out / 'root_values.parquet'}') ORDER BY name").fetchall() == \
        [("kind", '"full"'), ("line", '"v1/1.3"'), ("release", '"2026-12-06"')]
    assert db.execute(f"SELECT id FROM read_parquet('{out / 'scv.parquet'}') ORDER BY id").fetchall() == \
        [("s.2",), ("s.3",)]
    with pytest.raises(kc.Refused, match="broken chain"):
        kc.merge_tables(str(base), str(built), manifest, str(tmp_path / "out2"), "2026-11-22", "v1/1.3")
