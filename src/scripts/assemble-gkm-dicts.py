#!/usr/bin/env python3
"""
Assemble GKS dictionary NDJSON files into a single keyed JSON file.

For GCS sources, shards are downloaded one section at a time and deleted
after each section is processed, keeping disk usage minimal.

Output is written locally to /tmp/clinvar-gkm-{date}.json.gz by default, or to
the path given by --output.
Source files are removed after successful assembly unless --keep-source is used.

Usage:
  # From GCS (section-by-section download to minimise disk usage)
  python3 assemble-gkm-dicts.py gs://bucket/gkm-dicts/ 2026-05-03 --kind full

  # Also copy the bundle to GCS after assembly
  python3 assemble-gkm-dicts.py gs://bucket/gkm-dicts/ 2026-05-03 --kind full --copy-to-gcs

  # Keep source files for debugging
  python3 assemble-gkm-dicts.py gs://bucket/gkm-dicts/ 2026-05-03 --kind full --keep-source

  # A delta bundle (its baseline is the manifest's baseline_release), with its own output path
  python3 assemble-gkm-dicts.py gs://bucket/gkm-deltas/ 2026-05-03 --kind delta --baseline-release 2026-04-26 \
      --output /tmp/clinvar-gkm-delta-2026-05-03.json.gz

  # From local files
  python3 assemble-gkm-dicts.py ./gkm-dicts/ 2026-05-03 --kind full

The bundle's root carries, on lines of their own before the first section, schema_version (always the second line),
release (= the date argument), line (from SCHEMA_VERSION), kind, and, on a delta only, baseline_release.

Dependencies:
  pip install orjson  # required: it sets the published layout
"""
import argparse
import gzip
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from fnmatch import fnmatch
from pathlib import Path

# orjson is required, not an optimization: it sets the published layout (compact, raw UTF-8, sorted keys). The
# stdlib's json.dumps writes the same data in different text, which clinvar-gkm-parquet's round trip refuses (2026-10-31
# had to be republished).
try:
    import orjson
except ImportError:
    sys.exit(f"ERROR: {sys.executable} has no orjson, which sets the bundle's layout; pip install orjson, or run from another environment")


def json_loads(s):
    return orjson.loads(s)


def json_dumps_key(key):
    return orjson.dumps(key).decode()


def json_dumps_record(value):
    """A record's published text: compact, raw UTF-8, object keys sorted at every depth.

    Sorted keys make the text independent of the column order of the BigQuery tables and procedures, so the same
    record serializes to the same bytes in every release."""
    return orjson.dumps(value, option=orjson.OPT_SORT_KEYS).decode()


sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bundle_layout import KINDS, line_for
from gkm_json_cleanup import collapse_ext_values, order_unordered_arrays, strip_empty

# The clinvar-gkm bundle schema version this assembler emits (ADR 0004). Written as the
# bundle's first top-level key so a consumer can identify the version from the file alone.
# Tracks the schema $id version (w3id.org/clingen/schema/clinvar-gkm/<version>/); bump in
# lockstep with any MAJOR/MINOR/PATCH schema change.
SCHEMA_VERSION = "1.3.0"


# value_field of a section whose record is its NDJSON row WITHOUT the key field (the key field is the bundle key only).
WITHOUT_KEY = object()

# Change events (P4, shared contract C2): export-gkm-dicts.sh exports {S}.gkm_change_event, whose `id` column is the
# bundle key; the record is the other columns, with no id field. Always the last section.
CHANGE_EVENT_SECTION = ("changeEvent", "changeEvent-*.ndjson.gz", "id", WITHOUT_KEY)

# Dictionary sections in output order.
# Each tuple is (section_name, glob_pattern, key_field, value_field): value_field None = the record is the whole row
# (key field included); WITHOUT_KEY = the row without its key field; a name = that field holds the record (key/value).
SECTIONS = [
    ("sequenceReference", "sequenceReference-*.ndjson.gz", "key", "value"),
    ("location", "location-*.ndjson.gz", "key", "value"),
    ("allele", "allele-*.ndjson.gz", "key", "value"),
    ("copyNumberCount", "copyNumberCount-*.ndjson.gz", "key", "value"),
    ("copyNumberChange", "copyNumberChange-*.ndjson.gz", "key", "value"),
    ("gene", "gene-*.ndjson.gz", "key", "value"),
    ("variation", "variation-*.ndjson.gz", "id", None),
    ("condition", "condition-*.ndjson.gz", "id", None),
    ("conditionSet", "conditionSet-*.ndjson.gz", "id", None),
    ("therapy", "therapy-*.ndjson.gz", "key", "value"),
    ("therapyGroup", "therapyGroup-*.ndjson.gz", "key", "value"),
    ("submitter", "submitter-*.ndjson.gz", "key", "value"),
    # Proposition sections by meaning (1.1.0); export-gkm-dicts.sh PROP_SECTIONS writes one file set each.
    ("propositionPathogenicity", "propositionPathogenicity-*.ndjson.gz", "key", "value"),
    ("propositionOncogenicity", "propositionOncogenicity-*.ndjson.gz", "key", "value"),
    ("propositionSomaticClinicalImpact", "propositionSomaticClinicalImpact-*.ndjson.gz", "key", "value"),
    ("propositionClinvarCustom", "propositionClinvarCustom-*.ndjson.gz", "key", "value"),
    ("evidenceLine", ["evidenceLine-*.ndjson.gz", "vcv_evidenceLine-*.ndjson.gz", "rcv_evidenceLine-*.ndjson.gz"], "id", None),
    ("scv", "scv-*.ndjson.gz", "id", None),
    ("vcv", "vcv-*.ndjson.gz", "id", None),
    ("rcv", "rcv-*.ndjson.gz", "id", None),
    CHANGE_EVENT_SECTION,
]

WRITE_BUFFER_SIZE = 8 * 1024 * 1024  # 8MB write buffer
GZIP_COMPRESS_LEVEL = 3  # faster than default 9, minimal size difference on JSON


# ---------------------------------------------------------------------------
# Bundle assembly
# ---------------------------------------------------------------------------

def list_gcs_files(gcs_prefix):
    """List all files under a GCS prefix."""
    result = subprocess.run(
        ["gsutil", "ls", gcs_prefix.rstrip("/") + "/"],
        capture_output=True, text=True, check=True,
    )
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def match_gcs_files(all_gcs_files, glob_patterns):
    """Filter GCS file URIs by glob pattern(s)."""
    if isinstance(glob_patterns, str):
        glob_patterns = [glob_patterns]
    return sorted(
        uri for uri in all_gcs_files
        if any(fnmatch(uri.split("/")[-1], p) for p in glob_patterns)
    )


def download_files(gcs_uris, local_dir):
    """Download specific GCS URIs to a local directory in parallel."""
    subprocess.run(
        ["gsutil", "-m", "-q", "cp"] + gcs_uris + [local_dir + "/"],
        check=True,
    )
    return sorted(str(f) for f in Path(local_dir).glob("*.ndjson.gz"))


def resolve_local_files(local_dir, glob_patterns):
    """Resolve files matching glob pattern(s) from a local directory."""
    if isinstance(glob_patterns, str):
        glob_patterns = [glob_patterns]
    matched = []
    for pattern in glob_patterns:
        matched.extend(Path(local_dir).glob(pattern))
    return sorted(set(str(f) for f in matched))


def open_local_file(path):
    """Open a local file, auto-detecting gzip by magic bytes."""
    with open(path, "rb") as f:
        magic = f.read(2)
    if magic == b'\x1f\x8b':
        return gzip.open(path, "rt", encoding="utf-8")
    return open(path, "r", encoding="utf-8")


def clean_record(section, rec):
    """The publish-layer cleanup every record gets: null/empty values stripped (remove_empty parity), typed
    extension value_<type> keys collapsed to the polymorphic `value` at any depth, and the arrays whose order
    carries no meaning written in canonical order."""
    return order_unordered_arrays(section, collapse_ext_values(strip_empty(rec)))


def stream_passthrough(filepath, section, key_field, drop_key=False):
    """Yield (key_json, value_json) pairs; the value is the cleaned record (clean_record), without the key field when
    drop_key."""
    with open_local_file(filepath) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json_loads(line)
            key = rec.pop(key_field) if drop_key else rec[key_field]
            yield json_dumps_key(key), json_dumps_record(clean_record(section, rec))


def stream_kv(filepath, section, key_field, value_field):
    """
    Yield (key_json, value_json) pairs from key/value NDJSON records.
    The value (a JSON string or object) is cleaned like every record (clean_record).
    """
    with open_local_file(filepath) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json_loads(line)
            key_json = json_dumps_key(rec[key_field])
            raw = rec[value_field]
            obj = json_loads(raw) if isinstance(raw, str) else raw
            value_json = json_dumps_record(clean_record(section, obj))
            yield key_json, value_json


def open_output(output_path):
    """Open output file for writing."""
    if output_path.endswith(".gz"):
        return gzip.open(output_path, "wb", compresslevel=GZIP_COMPRESS_LEVEL)
    return open(output_path, "wb")


def root_values(release, kind, baseline_release=None):
    """The root values after schema_version, in their published order (shared contract C1)."""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}, got {kind!r}")
    if (kind == "delta") != (baseline_release is not None):
        raise ValueError("a delta needs baseline_release, and a full has none")
    values = [("release", release), ("line", line_for(SCHEMA_VERSION)), ("kind", kind)]
    if baseline_release is not None:
        values.append(("baseline_release", baseline_release))
    return values


def assemble(source, output_path, is_gcs, root=()):
    """
    Assemble all dictionary NDJSON sections into a single keyed JSON file.
    For GCS sources, downloads one section at a time to minimise disk usage.
    `root` is the (name, value) list written after schema_version (root_values); empty writes schema_version only.
    """
    section_count = 0
    total_entries = 0
    start_time = time.time()

    # List GCS files once upfront
    all_gcs_files = list_gcs_files(source) if is_gcs else []

    out = open_output(output_path)
    buf = bytearray()

    try:
        buf.extend(b"{\n")
        # Bundle self-identifies its schema version (ADR 0004) as the first top-level key.
        # first_section starts False so the first section gets its leading comma after this.
        buf.extend(f'  "schema_version": "{SCHEMA_VERSION}"'.encode())
        # Then the release metadata, one root value per line (shared contract C1).
        for name, value in root:
            buf.extend(f',\n  "{name}": {json_dumps_key(value)}'.encode())
        first_section = False

        for section_name, glob_pattern, key_field, value_field in SECTIONS:
            section_tmp = None
            try:
                if is_gcs:
                    matched_uris = match_gcs_files(all_gcs_files, glob_pattern)
                    if not matched_uris:
                        print(f"  Skipping {section_name} (no files matching {glob_pattern})")
                        continue
                    section_tmp = tempfile.mkdtemp(prefix=f"gks-{section_name[:6]}-")
                    local_files = download_files(matched_uris, section_tmp)
                else:
                    local_files = resolve_local_files(source, glob_pattern)
                    if not local_files:
                        print(f"  Skipping {section_name} (no files matching {glob_pattern})")
                        continue

                section_start = time.time()
                print(
                    f"  Assembling {section_name} from {len(local_files)} file(s)...",
                    end="", flush=True,
                )

                entry_count = 0
                first_entry = True
                header_written = False

                for filepath in local_files:
                    if value_field is None or value_field is WITHOUT_KEY:
                        pairs = stream_passthrough(filepath, section_name, key_field,
                                                   drop_key=value_field is WITHOUT_KEY)
                    else:
                        pairs = stream_kv(filepath, section_name, key_field, value_field)
                    for key_json, value_json in pairs:
                        if not header_written:
                            # Open the section lazily, on its first real entry, so a
                            # delta section with zero changed records is omitted
                            # entirely rather than emitted as "{}" — an empty section
                            # map violates the bundle schema's per-section
                            # minProperties:1. (schema_version is always written first,
                            # so a leading comma is always correct here.)
                            if not first_section:
                                buf.extend(b",\n")
                            first_section = False
                            buf.extend(f'  "{section_name}": {{\n'.encode())
                            header_written = True
                        if not first_entry:
                            buf.extend(b",\n")
                        first_entry = False
                        buf.extend(f"    {key_json}: {value_json}".encode())
                        entry_count += 1
                        if len(buf) >= WRITE_BUFFER_SIZE:
                            out.write(bytes(buf))
                            buf.clear()

                if header_written:
                    buf.extend(b"\n  }")
                    section_count += 1
                total_entries += entry_count
                elapsed = time.time() - section_start
                suffix = "" if header_written else " — omitted (empty)"
                print(f" {entry_count:,} entries ({elapsed:.1f}s){suffix}")

            finally:
                # Delete section shards immediately after processing
                if section_tmp:
                    shutil.rmtree(section_tmp, ignore_errors=True)

        buf.extend(b"\n}\n")
        out.write(bytes(buf))

    finally:
        out.close()

    elapsed = time.time() - start_time
    print(
        f"\nDone: {section_count} sections, "
        f"{total_entries:,} total entries in {elapsed:.1f}s"
        f" -> {output_path}"
    )


def derive_output_path(date):
    """Derive local output path from date."""
    return str(Path("/tmp") / f"clinvar-gkm-{date}.json.gz")


def derive_gcs_path(source, date):
    """Derive GCS output path from source bucket and date."""
    bucket = source.split("/")[2]
    return f"gs://{bucket}/{date}/release/clinvar-gkm-{date}.json.gz"


def cleanup_source(source):
    """Remove the source directory after successful assembly."""
    print(f"\nCleaning up source: {source}")
    if source.startswith("gs://"):
        subprocess.run(["gsutil", "-m", "rm", "-r", source], check=True)
    else:
        shutil.rmtree(source)
    print("  Source removed.")


def main():
    parser = argparse.ArgumentParser(
        description="Assemble GKS dictionary NDJSON files into a single keyed JSON file.",
    )
    parser.add_argument("source", help="Source directory (local path or gs:// URI)")
    parser.add_argument("date", help="ClinVar release date (YYYY-MM-DD); the bundle's root release")
    parser.add_argument("--kind", required=True, choices=KINDS, help="the bundle's root kind")
    parser.add_argument(
        "--baseline-release", default=None,
        help="the delta's baseline release (YYYY-MM-DD), the manifest's baseline_release; required with --kind delta",
    )
    parser.add_argument(
        "--keep-source", action="store_true",
        help="Keep source files after assembly (for debugging)",
    )
    parser.add_argument(
        "--copy-to-gcs", action="store_true",
        help="Copy the assembled bundle to GCS after local assembly",
    )
    parser.add_argument(
        "--output", default=None,
        help="Override the local output path (default: /tmp/clinvar-gkm-{date}.json.gz)",
    )
    args = parser.parse_args()

    if not re.match(r"^\d{4}-\d{2}-\d{2}$", args.date):
        parser.error(f"date must be YYYY-MM-DD format, got '{args.date}'")
    if args.kind == "delta" and not args.baseline_release:
        parser.error("--kind delta needs --baseline-release")
    if args.kind == "full" and args.baseline_release:
        parser.error("--baseline-release is for --kind delta only")
    if args.baseline_release and not re.match(r"^\d{4}-\d{2}-\d{2}$", args.baseline_release):
        parser.error(f"--baseline-release must be YYYY-MM-DD format, got '{args.baseline_release}'")

    source = args.source
    is_gcs = source.startswith("gs://")

    if not is_gcs and not Path(source).is_dir():
        parser.error(f"{source} is not a directory or GCS path")

    output_path = args.output if args.output else derive_output_path(args.date)

    print(f"Assembling GKS dictionaries from {source}")
    print(f"  Output: {output_path}")
    print(f"  Using {'orjson' if 'orjson' in sys.modules else 'stdlib json (pip install orjson for 10-50x speedup)'}")

    assemble(source, output_path, is_gcs, root_values(args.date, args.kind, args.baseline_release))

    if args.copy_to_gcs and is_gcs:
        gcs_path = derive_gcs_path(source, args.date)
        print(f"\nCopying bundle to GCS: {gcs_path}")
        subprocess.run(["gsutil", "-q", "cp", output_path, gcs_path], check=True)
        print("  Done.")

    if not args.keep_source:
        cleanup_source(source)
    else:
        print(f"\n  Source retained: {source}")


if __name__ == "__main__":
    main()
