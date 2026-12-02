"""compare-recoded.py, the 1.3.0 recode gate: an older full recoded with recode-1-3-0.py must equal the 1.3.0 full
of the same release record for record, once exactly the 1.3.0 additions are removed from the new one (the root
release values, the changeEvent section, the VCV/RCV id and version extensions and contributions). Any other
difference fails, whatever the record order inside a section."""

import copy
import gzip
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
SCRIPT = SCRIPTS / "compare-recoded.py"
spec = importlib.util.spec_from_file_location("compare_recoded", SCRIPT)
compare_recoded = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compare_recoded)
sys.path.insert(0, str(SCRIPTS))
from bundle_layout import section_rank  # noqa: E402


def assembled(bundle, sort_keys=True, ensure_ascii=False, in_order=True):
    """A bundle in the assembler's layout: root values (strings) on their own lines, one record per line."""
    lines = ["{\n"] + [f"  {json.dumps(k)}: {json.dumps(v)},\n" for k, v in bundle.items() if isinstance(v, str)]
    sections = [(k, v) for k, v in bundle.items() if not isinstance(v, str)]
    if in_order:
        sections.sort(key=lambda kv: section_rank(kv[0]))
    for i, (section, records) in enumerate(sections):
        body = ",\n".join(f"    {json.dumps(k, ensure_ascii=False)}: "
                          f"{json.dumps(r, separators=(',', ':'), sort_keys=sort_keys, ensure_ascii=ensure_ascii)}"
                          for k, r in records.items())
        lines.append(f'  "{section}": {{\n' + body + "\n  }" + ("," if i < len(sections) - 1 else "") + "\n")
    if not sections:
        lines[-1] = lines[-1].replace(",\n", "\n")
    return "".join(lines) + "}\n"


def write(path, bundle, **kw):
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write(assembled(bundle, **kw))
    return str(path)


REVIEW = {"name": "clinvarReviewStatus", "value": "criteria provided, single submitter"}


def vcv_old(key="VCV000012582.69"):
    return {"id": key, "type": "Statement", "extensions": [REVIEW], "direction": "supports"}


def vcv_new(key="VCV000012582.69", accession="VCV000012582", version="69"):
    record = vcv_old(key)
    record["extensions"] = [REVIEW, {"name": "clinvarVcvId", "value": accession},
                            {"name": "clinvarVcvVersion", "value": version}]
    record["contributions"] = [{"activityType": "created", "date": "2010-01-01", "type": "Contribution"}]
    return record


def rcv_new(key="RCV000000001.5"):
    return {"id": key, "type": "Statement", "extensions": [{"name": "clinvarRcvId", "value": "RCV000000001"},
                                                            {"name": "clinvarRcvVersion", "value": "5"}],
            "contributions": [{"activityType": "evaluated", "date": "2020-01-01", "type": "Contribution"}]}


SCV = {"clinvar.submission:SCV1.2": {"id": "clinvar.submission:SCV1.2", "name": "Sjögren", "n": 1.5},
       "clinvar.submission:SCV2.1": {"id": "clinvar.submission:SCV2.1", "name": "b"}}


def old_bundle():
    return {"schema_version": "1.2.0", "gene": {"g1": {"name": "A"}, "g2": {"name": "B"}}, "scv": copy.deepcopy(SCV),
            "vcv": {"VCV000012582.69": vcv_old()}, "rcv": {"RCV000000001.5": {"id": "RCV000000001.5",
                                                                               "type": "Statement"}}}


def new_bundle():
    return {"schema_version": "1.3.0", "release": "2026-11-29", "line": "v1/1.3", "kind": "full",
            # the record order inside a section may differ between two exports
            "gene": {"g2": {"name": "B"}, "g1": {"name": "A"}}, "scv": dict(reversed(list(copy.deepcopy(SCV).items()))),
            "vcv": {"VCV000012582.69": vcv_new()}, "rcv": {"RCV000000001.5": rcv_new()},
            "changeEvent": {"2026-11-29/scv/clinvar.submission:SCV1.2": {"event": "added"}}}


def run(tmp_path, old, new, *args, **kw):
    a, b = write(tmp_path / "old.json.gz", old, **kw), write(tmp_path / "new.json.gz", new)
    result = subprocess.run([sys.executable, str(SCRIPT), a, b, *args], capture_output=True, text=True)
    return result.returncode, result.stdout + result.stderr


def test_equal_after_removing_the_1_3_0_additions(tmp_path):
    # the old side is written as the stdlib writes it (escaped, unsorted): records are compared as parsed JSON
    code, out = run(tmp_path, old_bundle(), new_bundle(), ensure_ascii=True)
    assert code == 0, out
    assert out.rstrip().endswith("PASS: 0 difference(s) after removing the 1.3.0 additions from NEW")
    assert "changeEvent" not in out


def test_a_changed_record_fails_and_is_named(tmp_path):
    new = new_bundle()
    new["scv"]["clinvar.submission:SCV2.1"] = {"id": "clinvar.submission:SCV2.1", "name": "changed"}
    code, out = run(tmp_path, old_bundle(), new)
    assert code == 1 and "FAIL: 1 difference(s)" in out
    assert "differ: clinvar.submission:SCV2.1" in out


def test_keys_only_in_one_bundle_fail(tmp_path):
    old, new = old_bundle(), new_bundle()
    del new["gene"]["g1"]
    new["gene"]["g3"] = {"name": "C"}
    code, out = run(tmp_path, old, new)
    assert code == 1 and "only in OLD: g1" in out and "only in NEW: g3" in out


def test_a_section_only_in_one_bundle_fails(tmp_path):
    old, new = old_bundle(), new_bundle()
    old["submitter"] = {"s1": {"name": "Lab"}}  # sorts between gene and scv
    new["therapy"] = {"t1": {"name": "drug"}}   # sorts before submitter
    code, out = run(tmp_path, old, new)
    assert code == 1 and "only in OLD: s1" in out and "only in NEW: t1" in out
    assert "same" in out and "FAIL: 2 difference(s)" in out


def test_only_the_listed_extensions_and_fields_are_removed(tmp_path):
    new = new_bundle()
    new["vcv"]["VCV000012582.69"]["extensions"].append({"name": "somethingElse", "value": "x"})
    new["scv"]["clinvar.submission:SCV2.1"]["contributions"] = [{"activityType": "x"}]  # not removed on an SCV
    code, out = run(tmp_path, old_bundle(), new)
    assert code == 1 and "differ: VCV000012582.69" in out and "differ: clinvar.submission:SCV2.1" in out


def test_other_root_values_still_count(tmp_path):
    new = new_bundle()
    new["unexpected"] = "x"
    code, out = run(tmp_path, old_bundle(), new)
    assert code == 1 and "root unexpected: OLD='(absent)' NEW='x'" in out


def test_works_on_two_bundles_of_the_old_layout(tmp_path):
    code, out = run(tmp_path, old_bundle(), old_bundle())
    assert code == 0, out


def test_an_unreadable_bundle_is_exit_2(tmp_path):
    bad = tmp_path / "bad.json.gz"
    with gzip.open(bad, "wt") as f:
        f.write(json.dumps(old_bundle()))  # one line: not the published layout
    good = write(tmp_path / "new.json.gz", new_bundle())
    result = subprocess.run([sys.executable, str(SCRIPT), str(bad), good], capture_output=True, text=True)
    assert result.returncode == 2 and "ERROR" in result.stderr


def test_max_keys_limits_the_listing(tmp_path):
    old = old_bundle()
    old["gene"] = {f"g{i}": {"n": i} for i in range(20)}
    new = new_bundle()
    new["gene"] = {f"g{i}": {"n": -i} for i in range(1, 20)} | {"g0": {"n": 0}}
    code, out = run(tmp_path, old, new, "--max-keys", "3")
    import re
    assert code == 1 and re.search(r"differ +19\n", out)
    assert "differ: g1, g2, g3\n" in out


def test_strip_keeps_other_extensions_and_drops_an_emptied_list():
    rec = compare_recoded.strip_1_3_0_additions("rcv", rcv_new())
    assert rec == {"id": "RCV000000001.5", "type": "Statement"}
    rec = compare_recoded.strip_1_3_0_additions("vcv", vcv_new())
    assert rec == vcv_old()


def test_compare_exactly_for_the_replay_gate(tmp_path):
    a = write(tmp_path / "a.json.gz", new_bundle())
    b_bundle = new_bundle()
    b_bundle["release"] = "2026-12-06"
    b = write(tmp_path / "b.json.gz", b_bundle)
    report = compare_recoded.compare_bundles(a, b)
    assert report["root"] == {"release": ("2026-11-29", "2026-12-06")}
    assert compare_recoded.differences(report) == 1
    assert compare_recoded.differences(compare_recoded.compare_bundles(a, a)) == 0


def test_sections_out_of_order_are_reported_never_passed(tmp_path):
    old = old_bundle()
    old = {"schema_version": old["schema_version"], "scv": old["scv"], "gene": old["gene"], "vcv": old["vcv"],
           "rcv": old["rcv"]}
    code, out = run(tmp_path, old, new_bundle(), in_order=False)
    assert code == 1 and "out of the assembler's section order" in out
