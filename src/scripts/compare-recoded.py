#!/usr/bin/env python3
"""The 1.3.0 recode gate: compare an older line's full, recoded to 1.3.0's codings, with the 1.3.0 full of the same
release, record by record.

  python3 compare-recoded.py OLD_RECODED NEW [--max-keys N]

OLD_RECODED is a 1.2 full after docs/assets/scripts/recode-1-3-0.py; NEW is the 1.3.0 full of the same release. From
NEW it removes exactly what 1.3.0 added and recode-1-3-0.py can't give an older bundle:

  - the root values release, line, kind and baseline_release (P1);
  - the changeEvent section (P4);
  - on vcv and rcv records, the clinvarVcvId, clinvarVcvVersion, clinvarRcvId and clinvarRcvVersion extensions and
    the contributions field (P5).

schema_version is ignored. Every other difference is listed: root values, sections only in one bundle, and per
section the counts of keys only in OLD, only in NEW and in both with different records, with the first N keys of each.
Exit 0 when the bundles are equal, 1 when they differ, 2 when a bundle can't be read.

Records are compared as parsed JSON (the two writers' text may differ for equal data). It streams both bundles in
step, one section at a time, holding only one section's key -> digest map of OLD (about 200 bytes a record: ~1.5 GB
for the scv section of a full); the record order inside a section does not matter (fulls can re-export in a different
record order). Sections must be in the assembler's order (bundle_layout.SECTION_ORDER), as every bundle it writes is;
one that isn't is reported as a difference, never passed. Reads only the published layout (bundle_layout.py).

compare_bundles() is also the comparison of the replay gate (replay-gate.py), with nothing removed.
"""
import argparse
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bundle_layout import RELEASE_FIELDS, LayoutError, read_events, section_rank  # noqa: E402

try:
    import orjson

    def canonical(value):
        return orjson.dumps(value, option=orjson.OPT_SORT_KEYS)

    def parse(text):
        return orjson.loads(text)
except ImportError:  # the stdlib gives the same verdicts, more slowly
    def canonical(value):
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()

    def parse(text):
        return json.loads(text)

# What 1.3.0 added that an older bundle can't have (see the docstring).
ADDED_ROOT_VALUES = RELEASE_FIELDS
ADDED_SECTIONS = ("changeEvent",)
ADDED_EXTENSIONS = {
    "vcv": ("clinvarVcvId", "clinvarVcvVersion"),
    "rcv": ("clinvarRcvId", "clinvarRcvVersion"),
}
ADDED_FIELDS = {"vcv": ("contributions",), "rcv": ("contributions",)}


def strip_1_3_0_additions(section, record):
    """The record without the fields 1.3.0 added to its section (the record is changed in place)."""
    if not isinstance(record, dict):
        return record
    for field in ADDED_FIELDS.get(section, ()):
        record.pop(field, None)
    names = ADDED_EXTENSIONS.get(section)
    if names and isinstance(record.get("extensions"), list):
        kept = [e for e in record["extensions"] if not (isinstance(e, dict) and e.get("name") in names)]
        if kept:
            record["extensions"] = kept
        else:  # the assembler drops an empty list
            del record["extensions"]
    return record


def digest(value):
    return hashlib.blake2b(canonical(value), digest_size=16).digest()


class Sections:
    """A bundle read one section at a time: next_section() -> name or None; records() iterates the current one."""

    def __init__(self, path):
        self.path = path
        self.events = read_events(path)
        self.root = {}
        self.pending = None
        self.done = False

    def next_section(self):
        if self.pending is not None:  # the caller left records unread: skip them
            for _ in self.records():
                pass
        for event in self.events:
            if event[0] == "root":
                self.root[event[1]] = event[2]
            elif event[0] == "section":
                self.pending = event[1]
                return event[1]
        self.done = True
        return None

    def records(self):
        """(key, record text) for each record of the current section."""
        for event in self.events:
            if event[0] == "record":
                yield event[1], event[2]
            elif event[0] == "end":
                self.pending = None
                return
        raise LayoutError(f"{self.path}: section {self.pending} has no end")


def _new_report():
    return {"only_old": 0, "only_new": 0, "differ": 0, "same": 0, "duplicate": 0,
            "keys": {"only_old": [], "only_new": [], "differ": [], "duplicate": []}}


def _note(row, kind, key, max_keys):
    row[kind] += 1
    if len(row["keys"][kind]) < max_keys:
        row["keys"][kind].append(key)


def compare_bundles(old_path, new_path, *, transform_new=None, drop_new_sections=(), ignore_root=(), max_keys=10):
    """Compare two bundles record for record; return a report (see differences() and print_report()).

    transform_new(section, record) is applied to each parsed NEW record before comparing; NEW's sections in
    drop_new_sections are skipped; root values named in ignore_root are ignored on both sides."""
    old, new = Sections(old_path), Sections(new_path)
    sections, old_seen, new_seen = {}, [], []
    o, n = old.next_section(), new.next_section()
    while o is not None or n is not None:
        if n is not None and n in drop_new_sections:
            n = new.next_section()
            continue
        if o is not None and o == n:
            row = sections.setdefault(o, _new_report())
            held = {}
            for key, text in old.records():
                if key in held:
                    _note(row, "duplicate", f"OLD {key}", max_keys)
                held[key] = digest(parse(text))
            for key, text in new.records():
                record = parse(text)
                if transform_new is not None:
                    record = transform_new(n, record)
                if key not in held:
                    _note(row, "only_new", key, max_keys)
                    continue
                want = held[key]
                if want is None:
                    _note(row, "duplicate", f"NEW {key}", max_keys)
                    continue
                held[key] = None
                if want == digest(record):
                    row["same"] += 1
                else:
                    _note(row, "differ", key, max_keys)
            for key, value in held.items():
                if value is not None:
                    _note(row, "only_old", key, max_keys)
            del held
            old_seen.append(o)
            new_seen.append(n)
            o, n = old.next_section(), new.next_section()
            continue
        # The sections differ: both bundles are in the assembler's section order, so the one that sorts first is
        # missing from the other bundle.
        if n is None or (o is not None and section_rank(o) < section_rank(n)):
            row = sections.setdefault(o, _new_report())
            for key, _ in old.records():
                _note(row, "only_old", key, max_keys)
            old_seen.append(o)
            o = old.next_section()
        else:
            row = sections.setdefault(n, _new_report())
            for key, _ in new.records():
                _note(row, "only_new", key, max_keys)
            new_seen.append(n)
            n = new.next_section()
    # A section read twice, or out of the assembler's order, could not be compared in step: say so, never pass it.
    order_problems = sorted({s for seen in (old_seen, new_seen) for s in seen if seen.count(s) > 1}
                            | {s for seen in (old_seen, new_seen) for a, s in zip(seen, seen[1:])
                               if section_rank(a) > section_rank(s)})
    old_root = {k: v for k, v in old.root.items() if k not in ignore_root}
    new_root = {k: v for k, v in new.root.items() if k not in ignore_root}
    missing = object()
    root = {k: (old_root.get(k, missing), new_root.get(k, missing)) for k in sorted(set(old_root) | set(new_root))
            if old_root.get(k, missing) != new_root.get(k, missing)}
    root = {k: tuple("(absent)" if v is missing else v for v in pair) for k, pair in root.items()}
    return {"root": root, "sections": sections, "order_problems": order_problems}


def differences(report):
    """The number of differences in a report."""
    n = len(report["root"]) + len(report["order_problems"])
    for row in report["sections"].values():
        n += row["only_old"] + row["only_new"] + row["differ"] + row["duplicate"]
    return n


def print_report(report, old_label="OLD", new_label="NEW", out=sys.stdout):
    for name, (a, b) in report["root"].items():
        print(f"root {name}: {old_label}={a!r} {new_label}={b!r}", file=out)
    for name in report["order_problems"]:
        print(f"section {name}: appears twice or out of the assembler's section order, so it was not compared in "
              "step", file=out)
    width = max([len(s) for s in report["sections"]] + [10])
    for name, row in report["sections"].items():
        print(f"  {name:{width}s} same {row['same']:>11,d}  only {old_label} {row['only_old']:>9,d}  "
              f"only {new_label} {row['only_new']:>9,d}  differ {row['differ']:>9,d}"
              + (f"  duplicate {row['duplicate']:,d}" if row["duplicate"] else ""), file=out)
        for kind, label in (("only_old", f"only in {old_label}"), ("only_new", f"only in {new_label}"),
                            ("differ", "differ"), ("duplicate", "duplicate key")):
            if row["keys"][kind]:
                print(f"      {label}: " + ", ".join(row["keys"][kind]), file=out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("old_recoded", help="the older line's full, after recode-1-3-0.py")
    ap.add_argument("new", help="the 1.3.0 full of the same release")
    ap.add_argument("--max-keys", type=int, default=10, help="keys listed per kind of difference (default: 10)")
    a = ap.parse_args(argv)
    try:
        report = compare_bundles(a.old_recoded, a.new, transform_new=strip_1_3_0_additions,
                                 drop_new_sections=ADDED_SECTIONS,
                                 ignore_root=("schema_version",) + ADDED_ROOT_VALUES, max_keys=a.max_keys)
    except (LayoutError, OSError, ValueError, EOFError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    print_report(report, "OLD", "NEW")
    n = differences(report)
    print(f"{'PASS' if n == 0 else 'FAIL'}: {n:,d} difference(s) after removing the 1.3.0 additions from NEW")
    return 0 if n == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
