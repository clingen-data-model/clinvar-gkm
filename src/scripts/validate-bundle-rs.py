#!/usr/bin/env python3
"""Validate EVERY record of a real bundle (.json.gz) with jsonschema-rs. Run it through validate-bundle.sh --engine rs.

The same check as validate-bundle.py (the GA4GH gkm-toolkit engine), about 30 times faster, so a full bundle takes
minutes instead of hours:

- the same bundle schema, clinvar-gkm-bundle.schema.json, as JSON Schema Draft 2020-12 with formats not asserted
  (python-jsonschema's default, which the toolkit uses);
- the same registry: every schema in a json/ directory (or a profile directory inside one) under schema/, by its
  $id (as validate-schema-conformance.py's load_registry; jsonschema-rs resolves the root-relative $refs against the
  $id itself);
- the same document shape: the root values (schema_version, and from 1.3 release, line, kind, baseline_release) are
  validated once, as {<root values>} (failures are named `root`); then each chunk of records is validated as
  {<root values>, <section>: {key: record, ...}}, verbatim, and a failing chunk is re-validated record by record to
  name the failing records (against the bundle schema narrowed to the root values and that section, which gives the
  same result: see validator_for). When the root values fail, the chunks carry only schema_version, so a bad root
  value is reported once, not once per record;
- the same checks: schema_version equals the schema const, no section is empty, every record passes;
- with --release DATE --kind full|delta [--baseline-release DATE], the root release values must also be present and
  equal (bundle_layout.root_problems): release, line (from schema_version), kind, and baseline_release on a delta
  only.

It reads only the layout assemble-gkm-dicts.py writes: `{`, the root value lines (`  "<name>": "<string>",`, the
schema_version line first), then each section opened by `  "<section>": {`, one `    "<key>": {...}` record per line,
and closed by `  }`. Any other line stops the run (a root value after the first section, or twice, too), and a line
that does not hold exactly one record fails it, so a different layout can never skip a record. Use --engine toolkit
(validate-bundle.py) for any other JSON. The main process only splits lines; workers parse (orjson) and validate.

Usage: python validate-bundle-rs.py <bundle.json.gz> <repo_root> [--workers N] [--chunk N] [--max-print N]
                                    [--release DATE --kind full|delta [--baseline-release DATE]]
"""
import argparse
import collections
import importlib.metadata
import json
import multiprocessing as mp
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import jsonschema_rs
import orjson

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bundle_layout import ROOT_VALUE, SECTION, root_problems  # noqa: E402

BUNDLE_SCHEMA = "schema/clinvar-gkm/clinvar-gkm-bundle.schema.json"
G = {}


class LayoutError(Exception):
    pass


def load_resources(schema_root):
    """(id, schema) for every schema in a json/ directory, or a profile directory inside one, under schema_root,
    following links (load_registry's walk)."""
    resources, seen = {}, set()
    for dirpath, dirnames, filenames in os.walk(schema_root, followlinks=True):
        real = os.path.realpath(dirpath)
        if real in seen:  # guard against link cycles (nested submodules)
            dirnames[:] = []
            continue
        seen.add(real)
        # a module's json/ directory, or a profile directory inside it (va-spec json/acmg-2015/, ...)
        if "json" not in (os.path.basename(dirpath), os.path.basename(os.path.dirname(dirpath))):
            continue
        for fn in filenames:
            if fn.endswith(".md"):
                continue
            try:
                doc = json.loads((Path(dirpath) / fn).read_text())
            except (json.JSONDecodeError, OSError):
                continue
            if doc.get("$id"):
                resources.setdefault(doc["$id"], doc)
    return list(resources.items())


def no_retrieval(uri):
    """Refuse to fetch a $ref over the network (jsonschema-rs would): every schema comes from the local registry."""
    raise LookupError(f"{uri} is not in the local schema registry (no network retrieval)")


def local_registry(schema_root):
    """The jsonschema-rs registry of every schema load_resources finds under schema_root, with no network retrieval."""
    return jsonschema_rs.Registry(load_resources(schema_root), retriever=no_retrieval)


def _init(repo_root):
    root = Path(repo_root)
    G.update(schema=json.loads((root / BUNDLE_SCHEMA).read_text()), registry=local_registry(root / "schema"),
             validators={})


def narrowed(schema, keep):
    """The bundle schema with `properties` narrowed to the names in `keep` (allOf, if/then and the rest kept)."""
    schema = dict(schema)
    schema["properties"] = {k: s for k, s in schema["properties"].items() if k in keep}
    return schema


def validator_for(section, root_names):
    """The bundle schema with `properties` narrowed to the root values and this section, compiled on first use.

    Every document validated holds only those keys, so the narrowed schema gives the same result as the whole one
    (the root's additionalProperties: false still rejects an unknown section, and allOf is kept). It is narrowed
    because jsonschema-rs takes minutes to compile the whole bundle schema at once, but about a minute for all the
    sections one by one."""
    v = G["validators"].get(section)
    if v is None:
        v = G["validators"][section] = jsonschema_rs.Draft202012Validator(
            narrowed(G["schema"], set(root_names) | {"schema_version", section}), registry=G["registry"],
            validate_formats=False)
    return v


def root_failures(root, schema, registry):
    """Failures of the root values alone, validated as {<root values>} against the schema narrowed to them."""
    validator = jsonschema_rs.Draft202012Validator(narrowed(schema, set(root) | {"schema_version"}),
                                                   registry=registry, validate_formats=False)
    out = []
    for error in validator.iter_errors(root):
        path = "/".join(str(p) for p in error.instance_path) or "/"
        out.append(f"root: Bundle root does not match its JSON Schema at {path}: {error.message[:300]}")
    return out


def _check(task):
    """Validate one chunk of record lines; return (section, records, failures)."""
    root, section, lines = task
    try:
        records = orjson.loads(b"{" + b"".join(lines).rstrip().rstrip(b",") + b"}")
    except orjson.JSONDecodeError as e:
        return section, len(lines), [f"{section}: a chunk of {len(lines)} record lines is not valid JSON: {e}"]
    if len(records) != len(lines):  # a repeated key, or a line holding more than one record
        return section, len(lines), [f"{section}: {len(lines)} record lines hold {len(records)} distinct records"]
    validator = validator_for(section, root)
    if validator.is_valid({**root, section: records}):
        return section, len(records), []
    bad = []
    for key, record in records.items():
        doc = {**root, section: {key: record}}
        error = next(validator.iter_errors(doc), None)
        if error is not None:
            path = "/".join(str(p) for p in error.instance_path) or "/"
            bad.append(f"{section}/{key}: Bundle does not match its JSON Schema at {path}: {error.message[:300]}")
    if not bad:
        bad.append(f"{section}: chunk-level failure not reproducible per record")
    return section, len(records), bad


def tasks(stream, state, chunk, on_root):
    """Yield (root values, section, [record line, ...]) chunks, enforcing the assembler's layout.

    The root values are collected into state["root"]; on_root(root) is called once, before the first section (or at
    the closing brace), and returns the root values each chunk document carries."""
    section, buf, line_no, closed, doc_root = None, [], 0, False, None
    for line in stream:
        line_no += 1
        if closed:
            raise LayoutError(f"line {line_no}: text after the closing brace: {line[:120]!r}")
        if line.startswith(b'    "'):
            if section is None:
                raise LayoutError(f"line {line_no}: a record outside any section: {line[:120]!r}")
            buf.append(line)
            if len(buf) >= chunk:
                yield doc_root, section, buf
                buf = []
            continue
        if line_no == 1:
            if line != b"{\n":
                raise LayoutError(f"line 1 is not a lone opening brace: {line[:120]!r}")
            continue
        if section is not None and line in (b"  }\n", b"  },\n"):
            if buf:
                yield doc_root, section, buf
                buf = []
            section = None
            continue
        m = SECTION.match(line)
        if m and section is None:
            if doc_root is None:
                doc_root = on_root(state["root"])
            section = m.group(1).decode()
            state["seen"].append(section)
            continue
        m = ROOT_VALUE.match(line)
        if m and section is None:
            name = m.group(1).decode()
            if doc_root is not None:
                raise LayoutError(f"line {line_no}: root value {name} after the first section")
            if name in state["root"]:
                raise LayoutError(f"line {line_no}: root value {name} appears twice")
            state["root"][name] = json.loads(m.group(2))
            continue
        if line.rstrip(b"\n") == b"}" and section is None:
            if doc_root is None:
                doc_root = on_root(state["root"])
            closed = True
            continue
        raise LayoutError(f"line {line_no}: unexpected line: {line[:200]!r}")
    if section is not None or not closed:
        raise LayoutError("the bundle ends before its closing brace")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bundle")
    ap.add_argument("repo_root")
    ap.add_argument("--workers", type=int, default=max(1, mp.cpu_count() - 1))
    ap.add_argument("--chunk", type=int, default=2000)
    ap.add_argument("--max-print", type=int, default=20)
    ap.add_argument("--release", help="the release the bundle must say it holds (YYYY-MM-DD)")
    ap.add_argument("--kind", choices=("full", "delta"), help="the kind the bundle must say it is")
    ap.add_argument("--baseline-release", help="a delta's baseline release (YYYY-MM-DD)")
    a = ap.parse_args()

    try:
        root_problems({}, a.release, a.kind, a.baseline_release)
    except ValueError as e:
        ap.error(f"--release/--kind/--baseline-release: {e}")
    if not Path(a.bundle).is_file():
        sys.exit(f"ERROR: {a.bundle} is not a file")
    schema = json.loads((Path(a.repo_root) / BUNDLE_SCHEMA).read_text())
    const = schema["properties"]["schema_version"].get("const")
    t0 = time.time()
    counts, failures, nfail = {}, [], 0
    state = {"root": {}, "seen": []}

    def on_root(root):
        """Check the root values once; the chunks carry them only when they pass."""
        nonlocal nfail
        bad = root_failures(root, schema, local_registry(Path(a.repo_root) / "schema"))
        bad += [f"root: {p}" for p in root_problems(root, a.release, a.kind, a.baseline_release)]
        nfail += len(bad)
        failures.extend(bad[: max(0, a.max_print - len(failures))])
        if bad:
            return {"schema_version": root["schema_version"]} if "schema_version" in root else {}
        return dict(root)

    # Decompress in another process (pigz when present) so this one only splits lines.
    dec = subprocess.Popen([shutil.which("pigz") or "gzip", "-dc", a.bundle], stdout=subprocess.PIPE,
                           bufsize=1 << 24)
    try:
        with mp.Pool(a.workers, initializer=_init, initargs=(a.repo_root,)) as pool:
            pending = collections.deque()

            def drain(limit):
                nonlocal nfail
                while len(pending) > limit:  # bounded in-flight work: the bundle is never buffered in memory
                    section, n, bad = pending.popleft().get()
                    counts[section] = counts.get(section, 0) + n
                    nfail += len(bad)
                    failures.extend(bad[: max(0, a.max_print - len(failures))])

            for task in tasks(dec.stdout, state, a.chunk, on_root):
                pending.append(pool.apply_async(_check, (task,)))
                drain(a.workers * 4)
            drain(0)
    except LayoutError as e:
        dec.kill()
        dec.wait()
        sys.exit(f"ERROR: {a.bundle}: {e}\nThe rs engine reads only the assembler's one-record-per-line layout, so it "
                 "stopped rather than skip records. Validate other JSON with --engine toolkit.")
    if dec.wait() != 0:
        sys.exit(f"ERROR: {a.bundle} could not be decompressed")

    sv, seen = state["root"].get("schema_version"), state["seen"]
    total = sum(counts.values())
    print(f"bundle: {a.bundle}")
    print(f"schema_version: bundle={sv!r} schema const={const!r} -> {'OK' if sv == const else 'MISMATCH'}")
    others = {k: v for k, v in state["root"].items() if k != "schema_version"}
    print("root: " + (" ".join(f"{k}={v}" for k, v in others.items()) or "(no release values)")
          + (f"  [expected release={a.release} kind={a.kind}"
             + (f" baseline_release={a.baseline_release}" if a.baseline_release else "") + "]" if a.kind else ""))
    for s, n in counts.items():
        print(f"  {s:28s} {n:>10,d}")
    print(f"records: {total:,d}  failing: {nfail:,d}  ({time.time() - t0:,.0f} s, {a.workers} workers, "
          f"jsonschema-rs {importlib.metadata.version('jsonschema-rs')})")
    for f in failures:
        print("  FAIL", f)
    empty = [x for x in seen if counts.get(x, 0) == 0]
    if empty:
        print("  EMPTY sections:", ", ".join(empty))
    ok = sv == const and nfail == 0 and total > 0 and not empty
    print("PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
