"""bundle_layout.py: the published layout the release scripts read, with the 1.3.0 root values (shared contract C1),
and the older layout (schema_version only), which every reader must still accept."""

import gzip
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bundle_layout as B  # noqa: E402

LAYOUT_13 = (
    '{\n  "schema_version": "1.3.0",\n  "release": "2026-12-06",\n  "line": "v1/1.3",\n  "kind": "delta",\n'
    '  "baseline_release": "2026-11-29",\n  "scv": {\n    "k1": {"a":1},\n    "k\\"2": {"b":2}\n  },\n'
    '  "changeEvent": {\n    "2026-12-06/scv/k1": {"event":"added"}\n  }\n}\n'
)
LAYOUT_12 = '{\n  "schema_version": "1.2.0",\n  "gene": {\n    "g1": {"name":"A"}\n  }\n}\n'


def write(tmp_path, text, name="b.json.gz"):
    path = tmp_path / name
    with gzip.open(path, "wt") as f:
        f.write(text)
    return str(path)


def test_reads_the_1_3_layout(tmp_path):
    events = list(B.read_events(write(tmp_path, LAYOUT_13)))
    assert events[:5] == [("root", "schema_version", "1.3.0"), ("root", "release", "2026-12-06"),
                          ("root", "line", "v1/1.3"), ("root", "kind", "delta"),
                          ("root", "baseline_release", "2026-11-29")]
    assert events[5:] == [("section", "scv"), ("record", "k1", b'{"a":1}'), ("record", 'k"2', b'{"b":2}'),
                          ("end", "scv"), ("section", "changeEvent"),
                          ("record", "2026-12-06/scv/k1", b'{"event":"added"}'), ("end", "changeEvent")]
    assert B.read_root(write(tmp_path, LAYOUT_13)) == {"schema_version": "1.3.0", "release": "2026-12-06",
                                                       "line": "v1/1.3", "kind": "delta",
                                                       "baseline_release": "2026-11-29"}


def test_reads_the_1_2_layout(tmp_path):
    path = write(tmp_path, LAYOUT_12)
    assert B.read_root(path) == {"schema_version": "1.2.0"}
    assert [e[0] for e in B.read_events(path)] == ["root", "section", "record", "end"]


def test_reads_an_uncompressed_bundle(tmp_path):
    path = tmp_path / "b.json"
    path.write_text(LAYOUT_12)
    assert B.read_root(str(path)) == {"schema_version": "1.2.0"}


@pytest.mark.parametrize("text,error", [
    (LAYOUT_12.replace('  "gene": {', '  "release": "2026-12-06",\n  "release": "x",\n  "gene": {'), "appears twice"),
    (LAYOUT_12.replace("  }\n}", '  },\n  "release": "2026-12-06"\n}'), "after the first section"),
    (LAYOUT_12.replace('"schema_version": "1.2.0"', '"schema_version": 1'), "unexpected line"),
    (LAYOUT_12[:-2], "ends before its closing brace"),
])
def test_other_layouts_stop(tmp_path, text, error):
    with pytest.raises(B.LayoutError, match=error):
        list(B.read_events(write(tmp_path, text)))


def test_line_and_versions():
    assert B.line_for("1.3.0") == "v1/1.3"
    assert B.carries_release_fields("1.3.0") and B.carries_release_fields("2.0.0")
    assert not B.carries_release_fields("1.2.0") and not B.carries_release_fields(None)


FULL = {"schema_version": "1.3.0", "release": "2026-11-29", "line": "v1/1.3", "kind": "full"}
DELTA = {**FULL, "release": "2026-12-06", "kind": "delta", "baseline_release": "2026-11-29"}


def test_root_problems():
    assert B.root_problems({}) == []  # nothing expected: a sub-bundle may omit the values
    assert B.root_problems(FULL, "2026-11-29", "full") == []
    assert B.root_problems(DELTA, "2026-12-06", "delta", "2026-11-29") == []
    assert B.root_problems({"schema_version": "1.3.0"}, "2026-11-29", "full") == [
        "root release is missing (expected '2026-11-29')", "root line is missing (expected 'v1/1.3')",
        "root kind is missing (expected 'full')"]
    assert B.root_problems({**FULL, "baseline_release": "2026-11-22"}, "2026-11-29", "full") == [
        "root baseline_release is '2026-11-22', but a full has none"]
    assert B.root_problems({**DELTA, "line": "v1/1.2"}, "2026-12-06", "delta", "2026-11-29") == [
        "root line is 'v1/1.2', expected 'v1/1.3'"]


@pytest.mark.parametrize("args", [("2026-12-06", None), (None, "full"), ("2026-12-06", "delta"),
                                  ("2026-12-06", "full", "2026-11-29"), ("2026-12-06", "weekly")])
def test_root_problems_refuse_a_bad_expectation(args):
    with pytest.raises(ValueError):
        B.root_problems(FULL, *args)
