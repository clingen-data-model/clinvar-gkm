"""Load a script the docs publish (docs/assets/scripts/) as a module, and serve a fake data host to it.

keep-current.py and track-history.py import duckdb, which the test environment may not have: without it the module is
loaded against a stand-in, so the tests of its bundle reading still run, and the tests that need a database skip."""

import gzip
import hashlib
import importlib.util
import json
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]

try:
    import duckdb  # noqa: F401
    HAVE_DUCKDB = True
except ImportError:
    HAVE_DUCKDB = False


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / "docs/assets/scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    stub = not HAVE_DUCKDB and "duckdb" not in sys.modules
    if stub:
        sys.modules["duckdb"] = types.ModuleType("duckdb")
    before, sys.dont_write_bytecode = sys.dont_write_bytecode, True  # no __pycache__ in docs/assets/scripts
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.dont_write_bytecode = before
        if stub:
            del sys.modules["duckdb"]
    return mod


def assembled(bundle):
    """The bundle as assemble-gkm-dicts.py writes it: the root's string values one per line, then one compact record
    per line."""
    lines = ["{\n", ",\n".join(f'  "{k}": {json.dumps(v)}' for k, v in bundle.items() if isinstance(v, str))]
    for section, records in bundle.items():
        if isinstance(records, str):
            continue
        body = ",\n".join(f"    {json.dumps(k)}: {json.dumps(r, separators=(',', ':'), sort_keys=True)}"
                          for k, r in records.items())
        lines.append(f',\n  "{section}": {{\n' + body + "\n  }")
    return "".join(lines) + "\n}\n"


def gz(bundle):
    """The gzipped bytes of a bundle (mtime 0, so equal bundles give equal bytes)."""
    return gzip.compress(assembled(bundle).encode(), mtime=0)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


class Host:
    """Files by path, as the data host serves them; `fetch` stands in for the scripts' own."""

    def __init__(self):
        self.files = {}

    def put(self, path, data):
        self.files[path] = data if isinstance(data, bytes) else json.dumps(data).encode()
        return path

    def fetch(self, path, dest=None):
        data = self.files[path.lstrip("/")]
        if dest is None:
            return data
        Path(dest).write_bytes(data)
        return dest

    def line(self, line, schema_version, fulls, deltas):
        """Publish a line: fulls [(release, bundle)] as monthlies, deltas [(release, baseline, bundle, deleted)].
        Returns the line's index."""
        index = {"schema_version": schema_version, "datasets": {"monthly": [], "weekly": []}, "deltas": []}
        for release, bundle in fulls:
            data = gz(bundle)
            self.put(f"{line}/monthly/{release}.json.gz", data)
            index["datasets"]["monthly"].append({"name": f"clinvar-gkm_{release}", "release": release[:7],
                                                 "source_release": release, "sha256": sha256(data),
                                                 "path": f"{line}/monthly/{release}.json.gz"})
        for release, baseline, bundle, deleted in deltas:
            data = gz(bundle)
            path = self.put(f"{line}/deltas/{release}.json.gz", data)
            manifest = {"release": release, "baseline_release": baseline, "schema_version": schema_version,
                        "sha256": sha256(data), "counts": {"A": 0, "U": 0, "D": 0},
                        "sections": {s: {"added": 0, "updated": 0, "deleted": k} for s, k in deleted.items()}}
            index["deltas"].append({"release": release, "manifest": self.put(f"{line}/deltas/{release}.manifest.json",
                                                                             manifest),
                                    "bundle": {"path": path, "sha256": sha256(data)}})
        self.put(f"{line}/index.json", index)
        return index
