"""docs/assets/scripts/track-history.py builds a history table of the SCV, VCV and RCV statements from a full and the
weekly deltas. From 1.3.0 a bundle's root holds its release: the base takes it from there (an older full is found in
index.json by its sha256), and `update`, which walks across lines, checks each delta's root against the history."""

import argparse
import gzip
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from published_scripts import HAVE_DUCKDB, Host, gz, load  # noqa: E402

th = load("track-history")
needs_duckdb = pytest.mark.skipif(not HAVE_DUCKDB, reason="needs the duckdb package")

ROOT13 = {"schema_version": "1.3.0", "line": "v1/1.3"}


def write(path, bundle):
    path.write_bytes(gz(bundle))
    return str(path)


def test_the_root_comes_first(tmp_path):
    full = {**ROOT13, "release": "2026-11-29", "kind": "full", "scv": {"clinvar.submission:SCV1.1": {}}}
    events = list(th.read_bundle(write(tmp_path / "f.json.gz", full)))
    assert events[0] == ("root", {"schema_version": "1.3.0", "line": "v1/1.3", "release": "2026-11-29",
                                  "kind": "full"})
    assert events[1][:3] == ("record", "scv", "clinvar.submission:SCV1.1")


def test_other_root_lines_stop_it(tmp_path):
    path = tmp_path / "b.json.gz"
    path.write_bytes(gzip.compress(b'{\n  "schema_version": "1.3.0",\n  "scv": {\n    "a": {}\n  },\n'
                                   b'  "release": "2026-11-29"\n}\n'))
    with pytest.raises(ValueError, match="layout"):
        list(th.read_bundle(str(path)))


def scv(n, version, classification):
    return {f"clinvar.submission:SCV{n}.{version}": {"classification": {"name": classification}}}


def history(con):
    return con.execute("SELECT stable_id, key, classification, valid_from, valid_to FROM history "
                       "ORDER BY key, valid_from").fetchall()


@needs_duckdb
def test_a_1_3_full_needs_no_index(tmp_path, monkeypatch):
    def no_host(*a, **k):
        raise AssertionError("the base of a 1.3 full is read from its root, not index.json")
    monkeypatch.setattr(th, "fetch", no_host)
    full = write(tmp_path / "f.json.gz", {**ROOT13, "release": "2026-11-29", "kind": "full", "scv": scv(1, 1, "P")})
    con = th.connect(str(tmp_path / "h.duckdb"))
    th.cmd_base(con, argparse.Namespace(db="h", full=full, line="v1/1.1", from_release=None))
    assert con.execute("SELECT * FROM history_state").fetchall() == [("2026-11-29", "f.json.gz (v1/1.3)")]
    assert history(con) == [("SCV1", "clinvar.submission:SCV1.1", "P", "2026-11-29", None)]
    delta = write(tmp_path / "d.json.gz", {**ROOT13, "release": "2026-12-06", "kind": "delta",
                                           "baseline_release": "2026-11-29", "scv": scv(2, 1, "B")})
    with pytest.raises(th.Refused, match="is a delta bundle"):
        th.cmd_base(th.connect(str(tmp_path / "h2.duckdb")),
                    argparse.Namespace(db="h2", full=delta, line="v1/1.1", from_release=None))


def two_lines(host):
    """A 1.2 line ending at 11-29 and a 1.3 line whose first delta builds on its 11-29 checkpoint."""
    host.put("index.json", {"versions": {"1.2": {"line": "v1/1.2", "major": 1, "minor": 2, "index": "v1/1.2/index.json"},
                                         "1.3": {"line": "v1/1.3", "major": 1, "minor": 3, "index": "v1/1.3/index.json"}}})
    host.line("v1/1.2", "1.2.0", [("2026-11-22", {"schema_version": "1.2.0", "scv": scv(1, 1, "P")})],
              [("2026-11-29", "2026-11-22", {"schema_version": "1.2.0", "scv": scv(1, 2, "LP")},
                {"scv": ["clinvar.submission:SCV1.1"]})])


@needs_duckdb
def test_update_walks_from_a_1_2_full_across_into_the_1_3_line(tmp_path, monkeypatch):
    host = Host()
    two_lines(host)
    host.line("v1/1.3", "1.3.0", [], [("2026-12-06", "2026-11-29", {
        **ROOT13, "release": "2026-12-06", "kind": "delta", "baseline_release": "2026-11-29",
        "scv": scv(1, 3, "VUS"), "changeEvent": {"2026-12-06/scv/clinvar.submission:SCV1.3": {"event": "versioned"}}},
        {"scv": ["clinvar.submission:SCV1.2"]})])
    monkeypatch.setattr(th, "fetch", host.fetch)
    full = tmp_path / "m.json.gz"
    full.write_bytes(host.files["v1/1.2/monthly/2026-11-22.json.gz"])
    con = th.connect(str(tmp_path / "h.duckdb"))
    th.cmd_base(con, argparse.Namespace(db="h", full=str(full), line="v1/1.2", from_release=None))
    th.cmd_update(con, argparse.Namespace(cache=str(tmp_path / "cache"), to=None))
    assert history(con) == [
        ("SCV1", "clinvar.submission:SCV1.1", "P", "2026-11-22", "2026-11-29"),
        ("SCV1", "clinvar.submission:SCV1.2", "LP", "2026-11-29", "2026-12-06"),
        ("SCV1", "clinvar.submission:SCV1.3", "VUS", "2026-12-06", None),
    ]
    assert con.execute("SELECT last_release FROM history_state").fetchone() == ("2026-12-06",)


@needs_duckdb
def test_a_delta_whose_root_breaks_the_chain_is_refused(tmp_path, monkeypatch):
    host = Host()
    two_lines(host)
    host.line("v1/1.3", "1.3.0", [], [("2026-12-06", "2026-11-29", {
        **ROOT13, "release": "2026-12-06", "kind": "delta", "baseline_release": "2026-11-22",
        "scv": scv(1, 3, "VUS")}, {})])
    monkeypatch.setattr(th, "fetch", host.fetch)
    full = tmp_path / "m.json.gz"
    full.write_bytes(host.files["v1/1.2/monthly/2026-11-22.json.gz"])
    con = th.connect(str(tmp_path / "h.duckdb"))
    th.cmd_base(con, argparse.Namespace(db="h", full=str(full), line="v1/1.2", from_release=None))
    with pytest.raises(th.Refused, match="broken chain"):
        th.cmd_update(con, argparse.Namespace(cache=str(tmp_path / "cache"), to=None))
    assert con.execute("SELECT last_release FROM history_state").fetchone() == ("2026-11-29",)
