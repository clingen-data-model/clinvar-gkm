"""assemble-gkm-dicts.py sets the published text of every bundle record (full and delta), so the same record must
serialize to the same bytes in every release, whatever order BigQuery hands its fields in."""

import gzip
import importlib.util
import json
from pathlib import Path

import pytest

orjson = pytest.importorskip("orjson")

SCRIPTS = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("assemble_gkm_dicts", SCRIPTS / "assemble-gkm-dicts.py")
assemble_gkm_dicts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(assemble_gkm_dicts)


def write_ndjson(path, rows):
    with gzip.open(path, "wt", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def assemble(tmp_path, files):
    src = tmp_path / "src"
    src.mkdir(parents=True)
    for name, rows in files.items():
        write_ndjson(src / name, rows)
    out = tmp_path / "bundle.json.gz"
    assemble_gkm_dicts.assemble(str(src), str(out), is_gcs=False)
    return gzip.decompress(out.read_bytes()).decode("utf-8")


def test_record_keys_are_sorted_at_every_depth():
    rec = {"type": "X", "id": "a", "b": {"z": 1, "y": [{"q": 2, "p": 1}]}}
    assert assemble_gkm_dicts.json_dumps_record(rec) == '{"b":{"y":[{"p":1,"q":2}],"z":1},"id":"a","type":"X"}'


def test_record_text_is_compact_raw_utf8():
    assert assemble_gkm_dicts.json_dumps_record({"name": "Sjögren", "n": 1}) == '{"n":1,"name":"Sjögren"}'


def test_same_record_in_any_field_order_gives_the_same_bytes(tmp_path):
    ext = [{"name": "e", "value_string": "s"}]
    one = {"id": "clinvar:1", "type": "CategoricalVariant", "name": "v", "extensions": ext}
    two = {"extensions": [{"value_string": "s", "name": "e"}], "name": "v", "type": "CategoricalVariant",
           "id": "clinvar:1"}
    a = assemble(tmp_path / "a", {"variation-0.ndjson.gz": [one]})
    b = assemble(tmp_path / "b", {"variation-0.ndjson.gz": [two]})
    assert a == b
    assert '{"extensions":[{"name":"e","value":"s"}],"id":"clinvar:1","name":"v","type":"CategoricalVariant"}' in a


def test_layout_is_unchanged_apart_from_key_order(tmp_path):
    text = assemble(tmp_path, {
        "submitter-0.ndjson.gz": [
            {"key": "clinvar.submitter:1", "value": json.dumps({"type": "Agent", "id": "clinvar.submitter:1"})}
        ],
        "gene-0.ndjson.gz": [{"key": "ncbigene:1", "value": {"type": "Gene", "id": "ncbigene:1", "extensions": []}}],
    })
    assert text == (
        "{\n"
        f'  "schema_version": "{assemble_gkm_dicts.SCHEMA_VERSION}",\n'
        '  "gene": {\n'
        '    "ncbigene:1": {"id":"ncbigene:1","type":"Gene"}\n'
        "  },\n"
        '  "submitter": {\n'
        '    "clinvar.submitter:1": {"id":"clinvar.submitter:1","type":"Agent"}\n'
        "  }\n"
        "}\n"
    )
    assert list(json.loads(text)) == ["schema_version", "gene", "submitter"]


def test_condition_aliases_in_any_order_give_the_same_bytes(tmp_path):
    base = {"id": "clinvar.trait:454", "type": "MappableConcept", "conceptType": "Disease",
            "name": "Spermatogenic failure 2"}
    one = {**base, "aliases": ["ASPERMIOGENESIS FACTOR", "SPGF2"]}
    two = {**base, "aliases": ["SPGF2", "ASPERMIOGENESIS FACTOR"]}
    a = assemble(tmp_path / "a", {"condition-0.ndjson.gz": [one]})
    b = assemble(tmp_path / "b", {"condition-0.ndjson.gz": [two]})
    assert a == b
    assert json.loads(a)["condition"]["clinvar.trait:454"]["aliases"] == ["ASPERMIOGENESIS FACTOR", "SPGF2"]


def test_arrays_not_listed_keep_their_order(tmp_path):
    rec = {"id": "clinvar.trait:1", "type": "MappableConcept", "aliases": ["b", "a"],
           "mappings": [{"relation": "relatedMatch", "coding": {"code": "2"}},
                        {"relation": "exactMatch", "coding": {"code": "1"}}]}
    gene = {"id": "ncbigene:1", "type": "MappableConcept", "aliases": ["b", "a"]}
    text = assemble(tmp_path, {"condition-0.ndjson.gz": [rec],
                               "gene-0.ndjson.gz": [{"key": "ncbigene:1", "value": gene}]})
    bundle = json.loads(text)
    assert bundle["condition"]["clinvar.trait:1"]["aliases"] == ["a", "b"]
    assert [m["coding"]["code"] for m in bundle["condition"]["clinvar.trait:1"]["mappings"]] == ["2", "1"]
    assert bundle["gene"]["ncbigene:1"]["aliases"] == ["b", "a"]


# --- 1.3.0: root release values (shared contract C1) and the changeEvent section (C2) ------------------------------

GENE = {"key": "ncbigene:1", "value": {"type": "Gene", "id": "ncbigene:1"}}
EVENT = {"id": "2026-12-06/scv/clinvar.submission:SCV000024262.158", "release": "2026-12-06",
         "baseline_release": "2026-11-29", "section": "scv", "event": "versioned",
         "stable_id": "SCV000024262", "key": "clinvar.submission:SCV000024262.158",
         "previous_key": "clinvar.submission:SCV000024262.157", "version": 158, "previous_version": 157}


def assemble_with_root(tmp_path, files, *root):
    src = tmp_path / "src"
    src.mkdir(parents=True)
    for name, rows in files.items():
        write_ndjson(src / name, rows)
    out = tmp_path / "bundle.json.gz"
    assemble_gkm_dicts.assemble(str(src), str(out), is_gcs=False, root=assemble_gkm_dicts.root_values(*root))
    return gzip.decompress(out.read_bytes()).decode("utf-8")


def test_line_comes_from_the_schema_version():
    assert assemble_gkm_dicts.line_for("1.3.0") == "v1/1.3"
    assert assemble_gkm_dicts.line_for("2.0.1") == "v2/2.0"
    assert dict(assemble_gkm_dicts.root_values("2026-11-29", "full"))["line"] == \
        assemble_gkm_dicts.line_for(assemble_gkm_dicts.SCHEMA_VERSION)


def test_full_root_lines(tmp_path):
    text = assemble_with_root(tmp_path, {"gene-0.ndjson.gz": [GENE]}, "2026-11-29", "full")
    line = assemble_gkm_dicts.line_for(assemble_gkm_dicts.SCHEMA_VERSION)
    assert text.startswith(
        "{\n"
        f'  "schema_version": "{assemble_gkm_dicts.SCHEMA_VERSION}",\n'
        '  "release": "2026-11-29",\n'
        f'  "line": "{line}",\n'
        '  "kind": "full",\n'
        '  "gene": {\n'
    )
    assert "baseline_release" not in text
    assert list(json.loads(text)) == ["schema_version", "release", "line", "kind", "gene"]


def test_delta_root_lines_end_with_the_baseline(tmp_path):
    text = assemble_with_root(tmp_path, {"gene-0.ndjson.gz": [GENE]}, "2026-12-06", "delta", "2026-11-29")
    lines = text.splitlines(keepends=True)
    assert lines[1] == f'  "schema_version": "{assemble_gkm_dicts.SCHEMA_VERSION}",\n'
    assert lines[2:6] == ['  "release": "2026-12-06",\n', f'  "line": "{assemble_gkm_dicts.line_for(assemble_gkm_dicts.SCHEMA_VERSION)}",\n',
                          '  "kind": "delta",\n', '  "baseline_release": "2026-11-29",\n']
    assert lines[6] == '  "gene": {\n'


def test_root_lines_match_the_contracts_reader_patterns(tmp_path):
    import re
    text = assemble_with_root(tmp_path, {"gene-0.ndjson.gz": [GENE]}, "2026-12-06", "delta", "2026-11-29")
    root_value = re.compile(r'^  "([A-Za-z_]+)": ("[^"]*"),?\n$')
    section = re.compile(r'^  "([A-Za-z0-9_]+)": \{\n$')
    lines = text.splitlines(keepends=True)
    assert [root_value.match(x).group(1) for x in lines[1:6]] == [
        "schema_version", "release", "line", "kind", "baseline_release"]
    assert section.match(lines[6]).group(1) == "gene"


def test_a_bundle_with_no_sections_still_closes(tmp_path):
    text = assemble_with_root(tmp_path, {}, "2026-12-06", "delta", "2026-11-29")
    assert text.endswith('  "baseline_release": "2026-11-29"\n}\n')
    assert json.loads(text)["kind"] == "delta"


@pytest.mark.parametrize("args", [("2026-12-06", "delta"), ("2026-12-06", "full", "2026-11-29"),
                                  ("2026-12-06", "monthly")])
def test_root_values_refuse_a_bad_kind_or_baseline(args):
    with pytest.raises(ValueError):
        assemble_gkm_dicts.root_values(*args)


def as_exported(event):
    """A change event as export-gkm-dicts.sh writes it: key = the table's id, value = the other columns."""
    return {"key": event["id"], "value": {k: v for k, v in event.items() if k != "id"}}


def test_change_events_are_the_last_section_and_carry_no_id(tmp_path):
    rcv = {"id": "RCV000000001.1", "type": "Statement"}
    text = assemble_with_root(tmp_path, {"rcv-0.ndjson.gz": [rcv],
                                         "changeEvent-000000000000.ndjson.gz": [as_exported(EVENT)]},
                              "2026-12-06", "delta", "2026-11-29")
    bundle = json.loads(text)
    assert list(bundle)[-2:] == ["rcv", "changeEvent"]
    record = bundle["changeEvent"][EVENT["id"]]
    assert "id" not in record
    assert record == {k: v for k, v in EVENT.items() if k != "id"}
    assert isinstance(record["version"], int)


def test_change_event_nulls_are_stripped(tmp_path):
    added = {"id": "2026-12-06/vcv/VCV000000001.1", "release": "2026-12-06", "baseline_release": "2026-11-29",
             "section": "vcv", "event": "added", "stable_id": "VCV000000001", "key": "VCV000000001.1",
             "previous_key": None, "version": 1, "previous_version": None}
    text = assemble_with_root(tmp_path, {"changeEvent-0.ndjson.gz": [as_exported(added)]}, "2026-12-06", "delta",
                              "2026-11-29")
    assert json.loads(text)["changeEvent"]["2026-12-06/vcv/VCV000000001.1"] == {
        "release": "2026-12-06", "baseline_release": "2026-11-29", "section": "vcv", "event": "added",
        "stable_id": "VCV000000001", "key": "VCV000000001.1", "version": 1}


def test_change_event_section_constant():
    assert assemble_gkm_dicts.SECTIONS[-1] is assemble_gkm_dicts.CHANGE_EVENT_SECTION
    name, glob, key, value = assemble_gkm_dicts.CHANGE_EVENT_SECTION
    assert (name, glob, key, value) == ("changeEvent", "changeEvent-*.ndjson.gz", "key", "value")


def test_section_order_matches_the_shared_layout_module():
    import bundle_layout
    assert tuple(s[0] for s in assemble_gkm_dicts.SECTIONS) == bundle_layout.SECTION_ORDER


def _cli(tmp_path, *args):
    import subprocess
    import sys
    src = tmp_path / "src"
    src.mkdir(exist_ok=True)
    write_ndjson(src / "gene-0.ndjson.gz", [GENE])
    out = tmp_path / "out.json.gz"
    result = subprocess.run([sys.executable, str(SCRIPTS / "assemble-gkm-dicts.py"), str(src), "2026-12-06",
                             "--keep-source", "--output", str(out), *args], capture_output=True, text=True)
    return result, out


def test_cli_writes_the_delta_root(tmp_path):
    result, out = _cli(tmp_path, "--kind", "delta", "--baseline-release", "2026-11-29")
    assert result.returncode == 0, result.stderr
    bundle = json.loads(gzip.decompress(out.read_bytes()))
    assert (bundle["release"], bundle["kind"], bundle["baseline_release"]) == ("2026-12-06", "delta", "2026-11-29")


@pytest.mark.parametrize("args,message", [
    ((), "--kind"),
    (("--kind", "delta"), "--kind delta needs --baseline-release"),
    (("--kind", "full", "--baseline-release", "2026-11-29"), "--baseline-release is for --kind delta only"),
    (("--kind", "delta", "--baseline-release", "2026-11"), "must be YYYY-MM-DD"),
    (("--kind", "weekly"), "invalid choice"),
])
def test_cli_refuses_a_bad_root(tmp_path, args, message):
    result, out = _cli(tmp_path, *args)
    assert result.returncode == 2 and message in result.stderr
    assert not out.exists()
