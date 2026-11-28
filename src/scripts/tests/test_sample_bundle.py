"""sample-bundle.py must keep records verbatim, spread them over each section, and write a bundle the engines read."""

import gzip
import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "sample-bundle.py"


def assembled(sections, root=(("schema_version", "9.9.9"),)):
    lines = ["{\n", ",\n".join(f'  "{k}": "{v}"' for k, v in root)]
    for section, records in sections.items():
        body = ",\n".join(f"    {json.dumps(k)}: {json.dumps(r, separators=(',', ':'))}" for k, r in records.items())
        lines.append(f',\n  "{section}": {{\n' + body + "\n  }")
    return "".join(lines) + "\n}\n"


def run(tmp_path, sections, *args, root=(("schema_version", "9.9.9"),)):
    src, out = tmp_path / "full.json.gz", tmp_path / "sample.json.gz"
    with gzip.open(src, "wt") as f:
        f.write(assembled(sections, root))
    subprocess.run([sys.executable, SCRIPT, src, out, *args], check=True, capture_output=True)
    with gzip.open(out, "rt") as f:
        return f.read()


def test_sample_is_spread_verbatim_and_parses(tmp_path):
    big = {f"k{i:03d}": {"n": i, "s": "x é"} for i in range(200)}
    small = {"a": {"n": 1}, "b": {"n": 2}}
    text = run(tmp_path, {"big": big, "small": small}, "--fraction", "0.1", "--min", "5")
    sample = json.loads(text)
    assert sample["schema_version"] == "9.9.9"
    assert len(sample["big"]) == 20 and sample["small"] == small  # 10% of 200; all of a section below --min
    assert {int(k[1:]) // 20 for k in sample["big"]} == set(range(10))  # one in every tenth, not the first 20
    assert all(sample["big"][k] == big[k] for k in sample["big"])
    assert all(f'    "{k}": {json.dumps(big[k], separators=(",", ":"))}' in text for k in sample["big"])


def test_other_layouts_are_refused(tmp_path):
    src = tmp_path / "full.json.gz"
    with gzip.open(src, "wt") as f:
        f.write(json.dumps({"schema_version": "9.9.9", "big": {"a": {"n": 1}}}, indent=1))
    result = subprocess.run([sys.executable, SCRIPT, src, tmp_path / "o.json.gz"], capture_output=True, text=True)
    assert result.returncode != 0


def test_root_values_are_kept_in_order(tmp_path):
    """A 1.3.0 delta's root (release, line, kind, baseline_release) is copied as it is: a sample of a delta is a delta."""
    root = (("schema_version", "1.3.0"), ("release", "2026-12-06"), ("line", "v1/1.3"), ("kind", "delta"),
            ("baseline_release", "2026-11-29"))
    text = run(tmp_path, {"scv": {"a": {"n": 1}}, "changeEvent": {"e": {"n": 2}}}, root=root)
    assert text.startswith("{\n" + "".join(f'  "{k}": "{v}",\n' for k, v in root) + '  "scv": {\n')
    sample = json.loads(text)
    assert [(k, sample[k]) for k in list(sample)[:5]] == list(root) and list(sample)[5:] == ["scv", "changeEvent"]


def test_a_root_value_after_a_section_is_refused(tmp_path):
    src = tmp_path / "full.json.gz"
    with gzip.open(src, "wt") as f:
        f.write('{\n  "schema_version": "1.3.0",\n  "scv": {\n    "a": {}\n  },\n  "release": "2026-11-29"\n}\n')
    result = subprocess.run([sys.executable, SCRIPT, src, tmp_path / "o.json.gz"], capture_output=True, text=True)
    assert result.returncode != 0 and "layout" in result.stderr
