"""validate-bundle.sh --engine rs must give the toolkit's verdict, read only the assembler's layout, and gate every
published bundle (full and delta).

The end-to-end tests run the real engines through validate-bundle.sh, and are skipped when --check-setup says an engine
isn't ready (no uv, or a worktree without the va-spec submodule). The equivalence tests run both engines on bundles
with planted violations (in two small sections, and inside the layered ClinVar profiles) and need both.
"""

import copy
import gzip
import json
import re
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
WRAPPER = SCRIPTS / "validate-bundle.sh"
VERSION = json.loads((SCRIPTS.parents[1] / "schema/clinvar-gkm/clinvar-gkm-bundle.schema.json").read_text())[
    "properties"
]["schema_version"]["const"]

SUBMITTER = {"id": "clinvar.submitter:508969", "name": "Example Lab", "type": "Agent"}
SEQUENCE = {
    "moleculeType": "mRNA",
    "name": "NM_001034853.2",
    "refgetAccession": "SQ.I8T1QACHfV_rADwXq_tRoBbfhWN3nb-I",
    "residueAlphabet": "na",
    "type": "SequenceReference",
}


def good():
    return {
        "schema_version": VERSION,
        "sequenceReference": {SEQUENCE["refgetAccession"]: SEQUENCE},
        "submitter": {SUBMITTER["id"]: SUBMITTER},
    }


def assembled(bundle):
    """The bundle as assemble-gkm-dicts.py writes it: one compact record per line."""
    lines = ["{\n", f'  "schema_version": {json.dumps(bundle["schema_version"])}']
    for section, records in bundle.items():
        if section == "schema_version":
            continue
        body = ",\n".join(f"    {json.dumps(k)}: {json.dumps(r, separators=(',', ':'))}" for k, r in records.items())
        lines.append(f',\n  "{section}": {{\n' + body + ("\n" if body else "") + "  }")
    return "".join(lines) + "\n}\n"


def write(tmp_path, text):
    path = tmp_path / "bundle.json.gz"
    with gzip.open(path, "wt") as f:
        f.write(text)
    return path


def ready(engine):
    if subprocess.run([WRAPPER, "--check-setup", "--engine", engine], capture_output=True).returncode != 0:
        pytest.skip(f"validate-bundle.sh --check-setup --engine {engine} is not ready")


@pytest.fixture(scope="module")
def rs():
    ready("rs")


@pytest.fixture(scope="module")
def toolkit():
    ready("toolkit")


def validate(path, engine="rs"):
    result = subprocess.run([WRAPPER, str(path), "--engine", engine, "--workers", "1", "--max-print", "100"],
                            capture_output=True, text=True)
    return result.returncode, result.stdout + result.stderr


def failing_keys(out):
    return sorted(re.findall(r"^  FAIL (\S+): ", out, flags=re.MULTILINE))


def test_good_bundle_passes(tmp_path, rs):
    code, out = validate(write(tmp_path, assembled(good())))
    assert code == 0 and out.rstrip().endswith("PASS"), out
    assert "engine: rs" in out and "records: 2  failing: 0" in out


def test_bad_record_fails_and_is_named(tmp_path, rs):
    bundle = good()
    bundle["submitter"]["clinvar.submitter:2"] = {"id": "clinvar.submitter:2", "type": "NotAType"}
    code, out = validate(write(tmp_path, assembled(bundle)))
    assert code == 1 and "failing: 1" in out
    assert failing_keys(out) == ["submitter/clinvar.submitter:2"]


def test_wrong_schema_version_fails(tmp_path, rs):
    bundle = good()
    bundle["schema_version"] = "0.0.0"
    code, out = validate(write(tmp_path, assembled(bundle)))
    assert code == 1 and "MISMATCH" in out


def test_empty_section_fails(tmp_path, rs):
    bundle = good()
    bundle["condition"] = {}
    code, out = validate(write(tmp_path, assembled(bundle)))
    assert code == 1 and "EMPTY sections: condition" in out


def test_bundle_with_no_records_fails(tmp_path, rs):
    code, out = validate(write(tmp_path, assembled({"schema_version": VERSION})))
    assert code == 1 and out.rstrip().endswith("FAIL")


def test_repeated_key_fails(tmp_path, rs):
    text = assembled(good()).replace(
        f"    {json.dumps(SUBMITTER['id'])}:", f"    {json.dumps(SUBMITTER['id'])}: {{}},\n    {json.dumps(SUBMITTER['id'])}:"
    )
    code, out = validate(write(tmp_path, text))
    assert code == 1 and "2 record lines hold 1 distinct records" in out


@pytest.mark.parametrize(
    "text",
    [
        json.dumps(good()),  # one line: the toolkit reads it, rs must not pretend to
        json.dumps(good(), indent=2),  # a record spread over several lines
        json.dumps(good(), indent=4),  # records indented as the assembler indents them, but not one per line
        assembled(good())[:-3],  # truncated before the closing brace
    ],
    ids=["one-line", "indent-2", "indent-4", "truncated"],
)
def test_other_layouts_are_rejected_not_skipped(tmp_path, rs, text):
    code, out = validate(write(tmp_path, text))
    assert code != 0 and "PASS" not in out


def test_unreadable_bundle_fails(tmp_path, rs):
    path = tmp_path / "bundle.json.gz"
    path.write_bytes(gzip.compress(assembled(good()).encode())[:-20])
    code, _ = validate(path)
    assert code != 0


def planted():
    """A good bundle plus one violation of each kind in the two small sections, with distinct keys."""
    bundle = good()

    def submitter(key, **change):
        record = dict(SUBMITTER, id=key, **change)
        bundle["submitter"][key] = {k: v for k, v in record.items() if v is not None}

    def sequence(tag, **change):
        key = f"SQ.{tag:A<32}"  # a well-formed refget accession, so only the planted change can fail
        record = dict(SEQUENCE, refgetAccession=key, **change)
        bundle["sequenceReference"][key] = {k: v for k, v in record.items() if v is not None}

    submitter("clinvar.submitter:1")  # valid
    submitter("clinvar.submitter:2", type="NotAType")
    submitter("clinvar.submitter:3", bogus=1)  # unknown property
    submitter("clinvar.submitter:4", name=123)  # wrong type
    submitter("not-a-submitter-key")  # key outside the section's patternProperties
    sequence("valid")
    sequence("alphabet", residueAlphabet="xyz")  # not in the enum
    sequence("notype", type=None)  # missing required type
    sequence("extension", extensions=[{"name": "x"}])  # extension without a value
    bundle["sequenceReference"][f"SQ.{'list':A<32}"] = [copy.deepcopy(SEQUENCE)]  # not an object
    return bundle


PLANTED = sorted(
    ["submitter/clinvar.submitter:2", "submitter/clinvar.submitter:3", "submitter/clinvar.submitter:4",
     "submitter/not-a-submitter-key"]
    + [f"sequenceReference/SQ.{tag:A<32}" for tag in ("alphabet", "notype", "extension", "list")]
)


def test_engines_name_the_same_failing_records(tmp_path, rs, toolkit):
    path = write(tmp_path, assembled(planted()))
    rs_code, rs_out = validate(path, "rs")
    tk_code, tk_out = validate(path, "toolkit")
    assert rs_code == tk_code == 1, rs_out + tk_out
    assert failing_keys(rs_out) == failing_keys(tk_out) == PLANTED, rs_out + tk_out
    counts = re.compile(r"records: \S+  failing: \S+")
    assert counts.search(rs_out).group() == counts.search(tk_out).group()


# One real record per layered profile (published 2026-11-08), where the ClinVar profile narrows a GKS class through
# allOf/$ref and closes it with unevaluatedProperties: the keyword the two engines implement most differently. The VCV
# record also carries the 1.3.0 clinvarVcvId/clinvarVcvVersion extensions and contributions, which it didn't then.
PROFILE_RECORDS = json.loads((Path(__file__).parent / "fixtures/profile-records.json").read_text())


def at(path, value):
    def change(record):
        for step in path[:-1]:
            record = record[step]
        record[path[-1]] = value
    return change


PROFILE_CHANGES = {
    # section: (key template, {tag: change or None (unchanged, must pass)}, tags the profile allows)
    "variation": ("clinvar:90000{}", {
        "0": None,
        "1": at(["constraints", 0, "bogus"], 1),  # unknown property inside a constraint
        "2": at(["description"], "x"),  # allowed by the GKS class, not by the profile
        "3": at(["aliases"], ["x"]),  # allowed by the GKS class, not by the profile
        "4": at(["constraints", 0, "matchCharacteristic", "primaryCoding", "code"], 1),  # wrong type, 4 levels down
        "5": at(["constraints", 1, "copyChange"], "nope"),  # not in the enum
        "6": at(["mappings", 0, "coding", "bogus"], 1),  # unknown property inside a mapping's coding
        "7": at(["bogus"], 1),  # unknown top-level property
        "8": at(["constraints", 0, "relations", 0, "extensions"], [{"name": "x", "value": 1}]),
    }, set()),
    "vcv": ("VCV00325611{}.1-G-NP-NOCL", {
        "0": None,
        "1": at(["bogus"], 1),
        "2": at(["description"], "x"),
        "3": at(["reportedIn"], ["x"]),
        "4": at(["strength"], {"type": "MappableConcept", "name": "x"}),
        "5": at(["classification", "bogus"], 1),
        "6": at(["classification", "primaryCoding", "code"], 1),
        "7": at(["specifiedBy"], "x"),
        "8": at(["contributions", 0, "contributor"], "#/submitter/clinvar.submitter:1"),  # no contributor here
    }, set()),
    "scv": ("clinvar.submission:SCV00009048{}.1", {
        "0": None,
        "1": at(["contributions", 0, "bogus"], 1),
        "2": at(["description"], "x"),  # the SCV profile allows a description
        "3": at(["contributions", 0, "date"], 20131022),
        "4": at(["hasEvidenceLines"], ["#/evidenceLine/x"]),  # and evidence lines
        "5": at(["classification", "extensions", 0, "bogus"], 1),
        "6": at(["quality", "bogus"], 1),
        "7": at(["aliases"], ["x"]),
    }, {"2", "4"}),
}


def planted_in_profiles():
    bundle, failing = {"schema_version": VERSION}, []
    for section, (key, changes, allowed) in PROFILE_CHANGES.items():
        bundle[section] = {}
        for tag, change in changes.items():
            record = copy.deepcopy(PROFILE_RECORDS[section])
            if change:
                change(record)
                if tag not in allowed:
                    failing.append(f"{section}/{key.format(tag)}")
            bundle[section][key.format(tag)] = record
    return bundle, sorted(failing)


def test_rs_catches_violations_inside_the_layered_profiles(tmp_path, rs):
    bundle, failing = planted_in_profiles()
    code, out = validate(write(tmp_path, assembled(bundle)))
    assert code == 1 and failing_keys(out) == failing, out


def test_engines_agree_inside_the_layered_profiles(tmp_path, rs, toolkit):
    bundle, failing = planted_in_profiles()
    path = write(tmp_path, assembled(bundle))
    rs_code, rs_out = validate(path, "rs")
    tk_code, tk_out = validate(path, "toolkit")
    assert rs_code == tk_code == 1, rs_out + tk_out
    assert failing_keys(rs_out) == failing_keys(tk_out) == failing, rs_out + tk_out


def scv_as(section, code, system, *, name=None, coding_name=None, strength=None, direction="supports"):
    """The fixture SCV re-pointed at a proposition section with the given classification coding."""
    record = copy.deepcopy(PROFILE_RECORDS["scv"])
    record["proposition"] = f"#/{section}/SCV000090483-X"
    record["direction"] = direction
    coding = {"code": code, "system": system}
    if coding_name:
        coding["name"] = coding_name
    record["classification"]["name"] = name or code
    record["classification"]["primaryCoding"] = coding
    record.pop("strength", None)
    if strength:
        record["strength"] = {"type": "MappableConcept", "conceptType": "Strength", "name": strength[0].title(),
                              "primaryCoding": {"code": strength[0], "system": strength[1]}}
    return record


def without_coding(record):
    del record["classification"]["primaryCoding"]
    return record


ACMG, LP, V4 = ("ACMG Guidelines, 2015", "ClinGen Low Penetrance and Risk Allele Recommendations, 2024",
                "ACMG/AMP/CAP/ClinGen SVCv4.0")
CCV, AMP = "ClinGen/CGC/VICC Guidelines for Oncogenicity, 2022", "AMP/ASCO/CAP Guidelines, 2017"
PATH, ONCO, SCI = "propositionPathogenicity", "propositionOncogenicity", "propositionSomaticClinicalImpact"

STATEMENT_PROFILE_CASES = {
    # tag: (record, passes)
    "0": (scv_as(PATH, "pathogenic", ACMG, strength=("definitive", ACMG)), True),
    "1": (scv_as(PATH, "vus-high", V4, strength=("high", V4), direction="neutral"), True),
    "2": (scv_as(PATH, "vus-high", "SVC v4", direction="neutral"), False),  # old system
    "3": (scv_as(PATH, "benign/likely benign", "ClinVar", direction="disputes"), True),  # combined label
    "4": (scv_as(PATH, "vus-high", ACMG, direction="neutral"), False),  # code not in that system
    "5": (scv_as(PATH, "likely risk allele", LP, strength=("likely", LP)), True),  # strength in its own system
    "6": (scv_as(PATH, "likely risk allele", LP, strength=("likely", CCV)), False),  # strength system not allowed
    "7": (scv_as(ONCO, "benign", CCV, strength=("definitive", CCV), direction="disputes"), True),
    "8": (scv_as(ONCO, "benign", ACMG, strength=("definitive", ACMG), direction="disputes"), False),
    "9": (scv_as(SCI, "tier i", AMP, name="Tier I - Strong", coding_name="Tier I", strength=("strong", AMP)), True),
    "10": (scv_as(SCI, "tier 1", "AMP/ASCO/CAP (AAC) Guidelines, 2017", strength=("strong", AMP)), False),
    "11": (scv_as(SCI, "tier i", AMP, coding_name="Tier II", strength=("strong", AMP)), False),
    "12": (scv_as(SCI, "tier iii", AMP, coding_name="Tier III", direction="neutral"), True),
    "13": (scv_as(SCI, "tier iii", AMP, coding_name="Tier III", strength=("strong", AMP), direction="neutral"), False),
    "14": (scv_as(SCI, "tier i", AMP, strength=("strong", AMP)), False),  # no canonical name on the coding
    "15": (without_coding(scv_as(PATH, "pathogenic", ACMG)), False),  # classification must be coded
}
SCV_KEY = "clinvar.submission:SCV0000905{:0>2}.1"


def test_scv_statements_are_held_to_their_profiles(tmp_path, rs):
    bundle = {"schema_version": VERSION,
              "scv": {SCV_KEY.format(tag): record for tag, (record, _) in STATEMENT_PROFILE_CASES.items()}}
    failing = sorted(f"scv/{SCV_KEY.format(tag)}" for tag, (_, ok) in STATEMENT_PROFILE_CASES.items() if not ok)
    code, out = validate(write(tmp_path, assembled(bundle)))
    assert code == 1 and failing_keys(out) == failing, out


def test_engines_agree_on_the_scv_statement_profiles(tmp_path, rs, toolkit):
    bundle = {"schema_version": VERSION,
              "scv": {SCV_KEY.format(tag): record for tag, (record, _) in STATEMENT_PROFILE_CASES.items()}}
    path = write(tmp_path, assembled(bundle))
    assert failing_keys(validate(path, "rs")[1]) == failing_keys(validate(path, "toolkit")[1])


# ─── 1.3.0: the bundle root's release metadata (C1) ───

ROOT_SCALARS = ("schema_version", "release", "line", "kind", "baseline_release")


@pytest.fixture(scope="module")
def root_validator():
    """The bundle schema with its sections left out: only the root scalars and the root's own rules.

    The root is checked here, against the schema, because validate-bundle-rs.py validates each section's records
    with schema_version alone."""
    jsonschema_rs = pytest.importorskip("jsonschema_rs")
    schema = json.loads((SCRIPTS.parents[1] / "schema/clinvar-gkm/clinvar-gkm-bundle.schema.json").read_text())
    schema["properties"] = {k: v for k, v in schema["properties"].items() if k in ROOT_SCALARS}
    return jsonschema_rs.Draft202012Validator(schema)


FULL_ROOT = {"schema_version": VERSION, "release": "2026-11-29", "line": "v1/1.3", "kind": "full"}
DELTA_ROOT = dict(FULL_ROOT, release="2026-12-06", kind="delta", baseline_release="2026-11-29")


@pytest.mark.parametrize("root, ok", [
    (FULL_ROOT, True),
    (DELTA_ROOT, True),
    ({"schema_version": VERSION}, True),  # a sub-bundle or an example may leave them out
    ({k: v for k, v in DELTA_ROOT.items() if k != "baseline_release"}, False),  # a delta needs its baseline
    (dict(FULL_ROOT, baseline_release="2026-11-22"), False),  # a full has none
    (dict(FULL_ROOT, line="v1/1.2"), False),
    (dict(FULL_ROOT, line="1.3"), False),
    (dict(FULL_ROOT, kind="monthly"), False),
    (dict(FULL_ROOT, release="2026-11-29T00:00:00"), False),
    (dict(DELTA_ROOT, baseline_release="20261129"), False),
    (dict(FULL_ROOT, released="2026-11-29"), False),  # an unknown root property
], ids=["full", "delta", "neither", "delta-without-baseline", "full-with-baseline", "old-line", "bare-line",
        "unknown-kind", "datetime-release", "undashed-baseline", "unknown-property"])
def test_bundle_root_release_metadata(root_validator, root, ok):
    assert root_validator.is_valid(root) is ok


# ─── 1.3.0: change events (C2) ───

def change_event(event, n, section="scv", version=158, **change):
    """A ClinvarChangeEvent with the fields its event takes (record n of its section), keyed as the bundle keys it."""
    stable_id = {"scv": f"clinvar.submission:SCV{n:09d}", "vcv": f"VCV{n:09d}", "rcv": f"RCV{n:09d}"}.get(section, "x")
    record = {"release": "2026-12-06", "baseline_release": "2026-11-29", "section": section, "event": event,
              "stable_id": stable_id}
    if event != "deleted":
        record.update(key=f"{stable_id}.{version}", version=version)
    if event != "added":
        previous = version if event == "updated" else version - 1
        record.update(previous_key=f"{stable_id}.{previous}", previous_version=previous)
    record.update(change)
    record = {k: v for k, v in record.items() if v is not None}
    return f"2026-12-06/{section}/{record.get('key', record.get('previous_key'))}", record


CHANGE_EVENT_CASES = {
    # tag: ((key, record), passes)
    "added": (change_event("added", 24262), True),
    "updated": (change_event("updated", 12582, "vcv", 69), True),
    "versioned": (change_event("versioned", 24263), True),
    "deleted": (change_event("deleted", 13455, "rcv", 12), True),
    "versioned-no-previous-key": (change_event("versioned", 1, previous_key=None), False),
    "updated-no-previous-version": (change_event("updated", 2, previous_version=None), False),
    "added-with-previous-key": (change_event("added", 3, previous_key="clinvar.submission:SCV000000003.157"), False),
    "deleted-with-key": (change_event("deleted", 4, key="clinvar.submission:SCV000000004.158"), False),
    "added-no-version": (change_event("added", 5, version=None), False),
    "unknown-event": (change_event("moved", 6), False),
    "unknown-section": (change_event("added", 7, section="evidenceLine"), False),  # outside the key pattern too
    "extra-field": (change_event("added", 8, id="x"), False),
    "string-version": (change_event("added", 9, version="158"), False),
    "no-baseline": (change_event("added", 10, baseline_release=None), False),
    "datetime-release": (change_event("added", 11, release="2026-12-06T00:00:00"), False),
}


def change_event_bundle():
    bundle = {"schema_version": VERSION, "changeEvent": {}}
    failing = []
    for tag, ((key, record), ok) in CHANGE_EVENT_CASES.items():
        assert key not in bundle["changeEvent"], tag
        bundle["changeEvent"][key] = record
        if not ok:
            failing.append(f"changeEvent/{key}")
    # a key outside the section's pattern, holding a valid record
    _, record = change_event("added", 12)
    bundle["changeEvent"][record["key"]] = record
    failing.append(f"changeEvent/{record['key']}")
    return bundle, sorted(failing)


def test_change_events_are_held_to_their_event(tmp_path, rs):
    bundle, failing = change_event_bundle()
    code, out = validate(write(tmp_path, assembled(bundle)))
    assert code == 1 and failing_keys(out) == failing, out


# ─── 1.3.0: VCV and RCV versions and dates (C3) ───

def vcv(tag, change=None):
    record = copy.deepcopy(PROFILE_RECORDS["vcv"])
    record["id"] = f"VCV00325611{tag}.1-G-NP-NOCL"
    if change:
        change(record)
    return record["id"], record


def rcv(tag, change=None):
    """The fixture VCV made an RCV record: its id, proposition, evidence line, extensions and contribution."""
    record = copy.deepcopy(PROFILE_RECORDS["vcv"])
    record.update(
        id=f"RCV00345678{tag}.2-G-NP-NOCL", proposition="#/propositionClinvarCustom/RCV003456780-G-NP-NOCL",
        hasEvidenceLines=[f"#/evidenceLine/RCV00345678{tag}.2-G-NP-NOCL.contributing"],
        extensions=[{"name": "clinvarRcvId", "value": f"RCV00345678{tag}"}, {"name": "clinvarRcvVersion", "value": "2"},
                    {"name": "clinvarReviewStatus", "value": "no classification provided"}],
        contributions=[{"activityType": "evaluated", "date": "2024-07-29", "type": "Contribution"}])
    if change:
        change(record)
    return record["id"], record


def drop_extension(name):
    def change(record):
        record["extensions"] = [e for e in record["extensions"] if e["name"] != name]
    return change


def drop_contribution_date(record):
    del record["contributions"][0]["date"]


def drop(field):
    def change(record):
        del record[field]
    return change


AGGREGATE_CASES = {
    # tag: (section, record builder, change, passes)
    "0": ("vcv", vcv, None, True),
    "1": ("vcv", vcv, drop_extension("clinvarVcvVersion"), False),  # the version extension is required
    "2": ("vcv", vcv, drop_extension("clinvarVcvId"), True),
    "3": ("vcv", vcv, drop("contributions"), True),  # no dates, no contributions
    "4": ("vcv", vcv, at(["contributions", 0, "activityType"], "submitted"), False),  # an SCV activity
    "5": ("vcv", vcv, drop_contribution_date, False),
    "6": ("vcv", vcv, at(["extensions", 0], {"name": "clinvarRcvId", "value": "RCV003456780"}), False),
    "7": ("vcv", vcv, at(["extensions", 1, "value"], 1), False),  # a version is a string, as on the SCV
    "8": ("vcv", vcv, drop("extensions"), False),
    "9": ("vcv", vcv, at(["contributions", 1, "activityType"], "updated"), False),  # dropped: no new version
    "0r": ("rcv", rcv, None, True),
    "1r": ("rcv", rcv, drop_extension("clinvarRcvVersion"), False),
    "2r": ("rcv", rcv, at(["contributions", 0, "activityType"], "created"), False),  # an RCV is only evaluated
    "3r": ("rcv", rcv, at(["contributions", 0, "activityType"], "updated"), False),
    "4r": ("rcv", rcv, at(["extensions", 0], {"name": "clinvarVcvId", "value": "VCV003256118"}), False),
    "5r": ("rcv", rcv, drop_extension("clinvarReviewStatus"), True),  # a somatic priority layer has none
}


def aggregate_bundle():
    bundle, failing = {"schema_version": VERSION, "vcv": {}, "rcv": {}}, []
    for tag, (section, build, change, ok) in AGGREGATE_CASES.items():
        key, record = build(tag[0], change)
        assert key not in bundle[section], tag
        bundle[section][key] = record
        if not ok:
            failing.append(f"{section}/{key}")
    return bundle, sorted(failing)


def test_vcv_and_rcv_carry_their_version_and_dates(tmp_path, rs):
    bundle, failing = aggregate_bundle()
    code, out = validate(write(tmp_path, assembled(bundle)))
    assert code == 1 and failing_keys(out) == failing, out


def test_engines_agree_on_the_1_3_0_additions(tmp_path, rs, toolkit):
    events, failing_events = change_event_bundle()
    bundle, failing = aggregate_bundle()
    bundle["changeEvent"] = events["changeEvent"]
    path = write(tmp_path, assembled(bundle))
    rs_out, tk_out = validate(path, "rs")[1], validate(path, "toolkit")[1]
    assert failing_keys(rs_out) == failing_keys(tk_out) == sorted(failing + failing_events), rs_out + tk_out


@pytest.fixture
def stubbed_full_release(tmp_path):
    """The real release-gkm.sh among stubs that log their name and arguments, so nothing can reach GCS or R2."""
    scripts = tmp_path / "repo/src/scripts"
    scripts.mkdir(parents=True)
    (scripts / "release-gkm.sh").write_text((SCRIPTS / "release-gkm.sh").read_text())
    (scripts / "release-gkm.sh").chmod(0o755)
    log = tmp_path / "calls.log"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stub = f'#!/bin/sh\necho "$(basename "$0") $*" >> "{log}"\n'
    for path in (bin_dir / "gsutil", scripts / "export-gkm-dicts.sh", scripts / "upload-gkm-to-r2.sh"):
        path.write_text(stub)
        path.chmod(0o755)
    # release-gkm.sh runs the assembler with python3, so it logs from Python instead.
    (scripts / "assemble-gkm-dicts.py").write_text(
        f'import os, sys\nopen({str(log)!r}, "a").write(" ".join([os.path.basename(sys.argv[0])] + sys.argv[1:]) + "\\n")\n'
    )

    def run(validate_exit, *args):
        (scripts / "validate-bundle.sh").write_text(f"{stub}exit {validate_exit}\n")
        (scripts / "validate-bundle.sh").chmod(0o755)
        log.write_text("")
        result = subprocess.run(
            [scripts / "release-gkm.sh", "2026-01-01", "v0", *args],
            capture_output=True,
            text=True,
            env={"PATH": f"{bin_dir}:/usr/bin:/bin", "STAGE_DIR": str(tmp_path)},
        )
        calls = [line.split() for line in log.read_text().splitlines()]
        return result.returncode, result.stdout + result.stderr, calls

    return run


def names(calls):
    return [c[0] for c in calls]


def test_full_is_validated_with_rs_before_upload(stubbed_full_release):
    code, _, calls = stubbed_full_release(0, "--weekly")
    assert code == 0
    assert names(calls) == ["gsutil", "export-gkm-dicts.sh", "assemble-gkm-dicts.py", "validate-bundle.sh",
                            "upload-gkm-to-r2.sh"]
    assert calls[3][2:] == ["--engine", "rs", "--release", "2026-01-01", "--kind", "full"]
    assert calls[2][2:4] == ["2026-01-01", "--kind"] and calls[2][4] == "full" and "--baseline-release" not in calls[2]


def test_failed_full_validation_blocks_the_upload(stubbed_full_release):
    code, out, calls = stubbed_full_release(1, "--month-label=2026-01")
    assert code == 1 and "nothing was uploaded" in out
    assert "upload-gkm-to-r2.sh" not in names(calls)


def test_full_build_then_publish(stubbed_full_release):
    """The two calls run-release.sh makes: --no-upload before R2 changes, then --start-step=3 after the rollover."""
    code, _, calls = stubbed_full_release(0, "--weekly", "--no-upload")
    assert code == 0 and "validate-bundle.sh" in names(calls) and "upload-gkm-to-r2.sh" not in names(calls)
    code, _, calls = stubbed_full_release(1, "--weekly", "--start-step=3")
    assert code == 0 and names(calls) == ["upload-gkm-to-r2.sh"]


def test_dry_run_validates_nothing(stubbed_full_release):
    code, out, calls = stubbed_full_release(1, "--weekly", "--dry-run")
    assert code == 0 and "[dry-run] Would run: validate-bundle.sh" in out
    assert names(calls) == ["upload-gkm-to-r2.sh"]


# --- 1.3.0 root release values (shared contract C1) ----------------------------------------------------------------

BUNDLE_SCHEMA = json.loads((SCRIPTS.parents[1] / "schema/clinvar-gkm/clinvar-gkm-bundle.schema.json").read_text())
# The root properties come with workstream A's schema change; until it is merged a bundle that carries them can't pass.
needs_root_schema = pytest.mark.skipif("release" not in BUNDLE_SCHEMA["properties"],
                                       reason="the bundle schema has no root release properties yet (workstream A)")
LINE = "v{0}/{0}.{1}".format(*VERSION.split(".")[:2])


def with_root(release="2026-11-29", kind="full", baseline=None, **extra):
    root = {"schema_version": VERSION, "release": release, "line": LINE, "kind": kind}
    if baseline:
        root["baseline_release"] = baseline
    root.update(extra)
    return {**root, **{k: v for k, v in good().items() if k != "schema_version"}}


def assembled_root(bundle):
    """The assembler's layout with every root value (any string at the root) on its own line."""
    lines = ["{\n"] + [f"  {json.dumps(k)}: {json.dumps(v)},\n" for k, v in bundle.items() if isinstance(v, str)]
    sections = [(k, v) for k, v in bundle.items() if not isinstance(v, str)]
    for i, (section, records) in enumerate(sections):
        body = ",\n".join(f"    {json.dumps(k)}: {json.dumps(r, separators=(',', ':'))}" for k, r in records.items())
        lines.append(f'  "{section}": {{\n' + body + "\n  }" + ("," if i < len(sections) - 1 else "") + "\n")
    return "".join(lines) + "}\n"


def validate_expecting(path, *expect, engine="rs"):
    result = subprocess.run([WRAPPER, str(path), "--engine", engine, "--workers", "1", "--max-print", "100", *expect],
                            capture_output=True, text=True)
    return result.returncode, result.stdout + result.stderr


@needs_root_schema
def test_full_with_its_root_passes(tmp_path, rs):
    path = write(tmp_path, assembled_root(with_root()))
    code, out = validate_expecting(path, "--release", "2026-11-29", "--kind", "full")
    assert code == 0 and out.rstrip().endswith("PASS"), out
    assert f"root: release=2026-11-29 line={LINE} kind=full" in out


@needs_root_schema
def test_delta_with_its_root_passes(tmp_path, rs):
    path = write(tmp_path, assembled_root(with_root("2026-12-06", "delta", "2026-11-29")))
    code, out = validate_expecting(path, "--release", "2026-12-06", "--kind", "delta", "--baseline-release", "2026-11-29")
    assert code == 0 and out.rstrip().endswith("PASS"), out


@needs_root_schema
def test_root_values_are_optional_without_expectations(tmp_path, rs):
    code, out = validate(write(tmp_path, assembled_root(with_root())))
    assert code == 0, out


@pytest.mark.parametrize("expect,message", [
    (("--release", "2026-12-06", "--kind", "full"), "root release is '2026-11-29', expected '2026-12-06'"),
    (("--release", "2026-11-29", "--kind", "delta", "--baseline-release", "2026-11-22"),
     "root kind is 'full', expected 'delta'"),
])
def test_root_that_differs_from_the_expected_fails_once(tmp_path, rs, expect, message):
    code, out = validate_expecting(write(tmp_path, assembled_root(with_root())), *expect)
    assert code == 1 and message in out, out
    assert set(failing_keys(out)) == {"root"}  # the records still pass
    assert "records: 2 " in out


def test_a_1_2_bundle_has_no_root_to_match(tmp_path, rs):
    code, out = validate_expecting(write(tmp_path, assembled(good())), "--release", "2026-11-29", "--kind", "full")
    assert code == 1 and "root release is missing" in out and "root kind is missing" in out
    assert set(failing_keys(out)) == {"root"}


def test_a_bad_root_value_is_reported_once_not_per_record(tmp_path, rs):
    code, out = validate(write(tmp_path, assembled_root(with_root(kind="monthly"))))
    assert code == 1, out
    assert set(failing_keys(out)) == {"root"} and "records: 2 " in out


def test_engines_agree_on_a_bad_root(tmp_path, rs, toolkit):
    path = write(tmp_path, assembled_root(with_root(kind="monthly")))
    rs_code, rs_out = validate(path, "rs")
    tk_code, tk_out = validate(path, "toolkit")
    assert rs_code == tk_code == 1
    assert set(failing_keys(rs_out)) == set(failing_keys(tk_out)) == {"root"}


def test_engines_agree_on_an_expected_root(tmp_path, rs, toolkit):
    path = write(tmp_path, assembled(good()))
    expect = ("--release", "2026-11-29", "--kind", "full")
    rs_code, rs_out = validate_expecting(path, *expect, engine="rs")
    tk_code, tk_out = validate_expecting(path, *expect, engine="toolkit")
    assert rs_code == tk_code == 1
    for out in (rs_out, tk_out):
        assert "root release is missing" in out and set(failing_keys(out)) == {"root"}


@pytest.mark.parametrize("text", [
    assembled(good()).replace("  }\n}\n", '  },\n  "release": "2026-11-29"\n}\n'),
    assembled(good()).replace('{\n  "schema_version"', '{\n  "kind": "full",\n  "kind": "full",\n  "schema_version"'),
], ids=["after-a-section", "twice"])
def test_misplaced_root_values_are_rejected(tmp_path, rs, text):
    code, out = validate(write(tmp_path, text))
    assert code != 0 and "PASS" not in out and "root value" in out


@pytest.mark.parametrize("expect", [("--kind", "delta", "--release", "2026-12-06"), ("--release", "2026-12-06"),
                                    ("--kind", "full", "--release", "2026-12-06", "--baseline-release", "2026-11-29")])
def test_incomplete_expectations_are_a_usage_error(tmp_path, rs, expect):
    code, out = validate_expecting(write(tmp_path, assembled(good())), *expect)
    assert code == 2 and "--release/--kind/--baseline-release" in out
