"""The published bundle layout (assemble-gkm-dicts.py writes it) and its root values, for the release scripts.

    {
      "schema_version": "1.3.0",
      "release": "2026-11-29",
      "line": "v1/1.3",
      "kind": "delta",
      "baseline_release": "2026-11-22",
      "scv": {
        "<key>": {...},
        ...
      },
      ...
    }

Root values are lines of their own before the first section; a full has no baseline_release line. Bundles of the 1.2
line and older have only the schema_version line. Every reader here stops on any other line, so a different layout can
never skip a record. Standard library only.
"""
import gzip
import json
import re

# Shared contract C1: a root scalar line and a section line.
ROOT_VALUE = re.compile(rb'^  "([A-Za-z_]+)": ("[^"]*"),?\n$')
SECTION = re.compile(rb'^  "([A-Za-z0-9_]+)": \{\n$')

# The order assemble-gkm-dicts.py writes the sections in (its SECTIONS; a test keeps the two equal).
SECTION_ORDER = (
    "sequenceReference", "location", "allele", "copyNumberCount", "copyNumberChange", "gene", "variation",
    "condition", "conditionSet", "therapy", "therapyGroup", "submitter", "propositionPathogenicity",
    "propositionOncogenicity", "propositionSomaticClinicalImpact", "propositionClinvarCustom", "evidenceLine", "scv",
    "vcv", "rcv", "changeEvent",
)


def section_rank(section):
    """A section's place in SECTION_ORDER; a section not listed sorts after them, by name."""
    return (SECTION_ORDER.index(section), "") if section in SECTION_ORDER else (len(SECTION_ORDER), section)


# The root values the 1.3.0 release metadata adds (P1), in the order the assembler writes them.
RELEASE_FIELDS = ("release", "line", "kind", "baseline_release")
KINDS = ("full", "delta")


class LayoutError(Exception):
    pass


def line_for(schema_version):
    """The release line of a schema version: 1.3.0 -> v1/1.3."""
    major, minor = schema_version.split(".")[:2]
    return f"v{major}/{major}.{minor}"


def carries_release_fields(schema_version):
    """True for a schema version whose bundles must carry the release metadata root values (1.3 and later)."""
    try:
        return tuple(int(p) for p in schema_version.split(".")[:2]) >= (1, 3)
    except (AttributeError, ValueError):
        return False


def open_bundle(path):
    """A bundle opened for binary line reading, gzipped or not (by its magic bytes)."""
    with open(path, "rb") as f:
        magic = f.read(2)
    return gzip.open(path, "rb") if magic == b"\x1f\x8b" else open(path, "rb")


def record_key(body):
    """The decoded key of a record line's body (`"<key>": {...}`), and the offset of the record's text."""
    end = body.find(b'"', 1)
    if end > 0 and b"\\" not in body[1:end]:
        key = body[1:end].decode("utf-8")
    else:  # an escape in the key: let the JSON decoder find where it ends
        key, end = json.JSONDecoder().raw_decode(body.decode("utf-8"))
        if not isinstance(key, str):
            raise LayoutError(f"a record key is not a string: {body[:120]!r}")
        end -= 1
    if body[end + 1:end + 3] != b": ":
        raise LayoutError(f"not a record line: {body[:120]!r}")
    return key, end + 3


def read_events(path):
    """Yield ("root", name, value), ("section", name), ("record", key, text) and ("end", name) from a bundle.

    `text` is the record's JSON text (bytes), without its key, trailing comma or newline. Root values may come only
    before the first section, and each only once."""
    section, line_no, closed, seen_section, root = None, 0, False, False, set()
    with open_bundle(path) as f:
        for line in f:
            line_no += 1
            if closed:
                raise LayoutError(f"{path}: line {line_no}: text after the closing brace: {line[:120]!r}")
            if line.startswith(b'    "'):
                if section is None:
                    raise LayoutError(f"{path}: line {line_no}: a record outside any section: {line[:120]!r}")
                body = line[4:].rstrip(b"\n")
                if body.endswith(b","):
                    body = body[:-1]
                key, start = record_key(body)
                yield "record", key, body[start:]
                continue
            if line_no == 1:
                if line != b"{\n":
                    raise LayoutError(f"{path}: line 1 is not a lone opening brace: {line[:120]!r}")
                continue
            if section is not None and line in (b"  }\n", b"  },\n"):
                yield "end", section
                section = None
                continue
            if section is None:
                m = SECTION.match(line)
                if m:
                    section = m.group(1).decode()
                    seen_section = True
                    yield "section", section
                    continue
                m = ROOT_VALUE.match(line)
                if m:
                    name = m.group(1).decode()
                    if seen_section:
                        raise LayoutError(f"{path}: line {line_no}: root value {name} after the first section")
                    if name in root:
                        raise LayoutError(f"{path}: line {line_no}: root value {name} appears twice")
                    root.add(name)
                    yield "root", name, json.loads(m.group(2))
                    continue
                if line.rstrip(b"\n") == b"}":
                    closed = True
                    continue
            raise LayoutError(f"{path}: line {line_no}: unexpected line (not the published bundle layout): "
                              f"{line[:200]!r}")
    if section is not None or not closed:
        raise LayoutError(f"{path}: the bundle ends before its closing brace")


def read_root(path):
    """The bundle's root values {name: value}, reading only up to its first section."""
    root = {}
    for event in read_events(path):
        if event[0] != "root":
            break
        root[event[1]] = event[2]
    return root


def root_problems(root, release=None, kind=None, baseline_release=None):
    """What is wrong with a bundle's root values for an expected release (empty when nothing is).

    With no expectation given, nothing is required (sub-bundles and examples may omit the values). Given release and
    kind, the root must carry release, line (from its schema_version) and kind with these values, and, for a delta,
    baseline_release; a full must have no baseline_release."""
    if release is None and kind is None and baseline_release is None:
        return []
    if release is None or kind is None:
        raise ValueError("give both release and kind")
    if kind not in KINDS:
        raise ValueError(f"kind must be full or delta, got {kind!r}")
    if kind == "delta" and baseline_release is None:
        raise ValueError("a delta needs its baseline_release")
    if kind == "full" and baseline_release is not None:
        raise ValueError("a full has no baseline_release")
    want = {"release": release, "kind": kind}
    problems = []
    sv = root.get("schema_version")
    if isinstance(sv, str) and sv.count(".") >= 1:
        want["line"] = line_for(sv)
    else:
        problems.append(f"root schema_version is {sv!r}, so the line can't be checked")
    if kind == "delta":
        want["baseline_release"] = baseline_release
    for name in RELEASE_FIELDS:
        if name == "line" and "line" not in want:
            continue
        if name in want:
            if name not in root:
                problems.append(f"root {name} is missing (expected {want[name]!r})")
            elif root[name] != want[name]:
                problems.append(f"root {name} is {root[name]!r}, expected {want[name]!r}")
        elif name in root:
            problems.append(f"root {name} is {root[name]!r}, but a {kind} has none")
    return problems
