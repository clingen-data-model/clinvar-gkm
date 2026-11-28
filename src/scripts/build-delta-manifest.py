#!/usr/bin/env python3
"""Build manifest.json for a GKS delta release from {dataset}.gkm_change_log.

Usage: build-delta-manifest.py <release_date> <dataset_version> <output_path>
       build-delta-manifest.py --baseline <release_date>

--baseline prints the release's baseline_release (the release before it, from clinvar_ingest.schema_on) and stops; it
fails when the release has none. release-gkm-delta.sh uses it to give the delta bundle the same baseline_release root
value that the manifest gets (release_pair is the one source of both).
"""
import json
import os
import subprocess
import sys

# dict table_name -> bundle section (mirrors assemble-gkm-dicts.py SECTIONS)
TABLE_SECTION = {
    "gkm_dict_sequence_reference": "sequenceReference",
    "gkm_dict_location": "location",
    "gkm_dict_allele": "allele",
    "gkm_dict_copy_number_count": "copyNumberCount",
    "gkm_dict_copy_number_change": "copyNumberChange",
    "gkm_dict_gene": "gene",
    "gkm_dict_variation": "variation",
    "gkm_dict_condition": "condition",
    "gkm_dict_condition_set": "conditionSet",
    "gkm_dict_therapy": "therapy",
    "gkm_dict_therapygroup": "therapyGroup",
    "gkm_dict_submitter": "submitter",
    "gkm_dict_proposition": "proposition",
    "gkm_dict_vcv_proposition": "proposition",
    "gkm_dict_rcv_proposition": "proposition",
    "gkm_dict_evidence_line": "evidenceLine",
    "gkm_dict_vcv_evidence_line": "evidenceLine",
    "gkm_dict_rcv_evidence_line": "evidenceLine",
    "gkm_dict_scv": "scv",
    "gkm_dict_vcv": "vcv",
    "gkm_dict_rcv": "rcv",
}

# The 3 proposition dicts are delivered as 4 bundle sections by meaning (1.1.0), so a proposition
# change-log row maps to a section by its ROW CONTENT, not just its table. Each key encodes its type code
# ({scv}-CODE / accession-...-PROPTYPE-...), so a type change is a new key (A) + old key gone (D), never a
# section-migrating U: A/U resolve the section from the CURRENT table and D from the BASELINE table. The
# section is clinvar_ingest.gkm_proposition_section(type), the one canonical mapping the statement procs
# and export-gkm-dicts.sh use; it raises on an unmapped type.
PROP_TABLES = ("gkm_dict_proposition", "gkm_dict_vcv_proposition", "gkm_dict_rcv_proposition")
PROP_SECTION_EXPR = "`clinvar_ingest.gkm_proposition_section`(JSON_VALUE(p.value,'$.type'))"
PROJECT = os.environ.get("CLOUDSDK_CORE_PROJECT", "clingen-dev")

# Change events (P4): the delta's changeEvent section is {S}.delta_gkm_change_event (gkm_delta_build: this release's
# rows of gkm_change_event, which accumulates over the line), all adds; export-gkm-dicts.sh --delta exports that table.
# gkm_change_event is not in the change log (the log is built before the events are), so it is counted here.
CHANGE_EVENT_SECTION = "changeEvent"
CHANGE_EVENT_COUNT_SQL = "SELECT COUNT(*) AS n FROM `{ds}.delta_gkm_change_event`"


def bq_json(sql):
    # --max_rows: `bq query` defaults to returning only 100 rows, which silently
    # truncates the change-log scan (undercounting A/U and dropping most D pks from
    # the manifest). Set a ceiling far above any realistic per-release delta size.
    out = subprocess.run(
        ["bq", "query", f"--project_id={PROJECT}", "--use_legacy_sql=false",
         "--format=json", "--quiet", "--nouse_cache", "--max_rows=100000000", sql],
        capture_output=True, text=True, check=True,
    )
    return json.loads(out.stdout or "[]")


def release_pair(release):
    """(compare_release, baseline_release) of a release, from schema_on.

    Derived from schema_on (NOT from change-log rows) so a zero-change release still reports its true baseline instead
    of a spurious null (which is reserved for the genuine first release, where prev_release_date IS NULL)."""
    rel = bq_json(
        f"SELECT CAST(release_date AS STRING) AS compare, "
        f"CAST(prev_release_date AS STRING) AS baseline "
        f"FROM `clinvar_ingest.schema_on`(DATE '{release}')"
    )
    compare = rel[0]["compare"] if rel else release
    baseline = rel[0]["baseline"] if rel else None   # null only on the true first release
    return compare, baseline


def change_event_count(ds):
    rows = bq_json(CHANGE_EVENT_COUNT_SQL.format(ds=ds))
    return int(rows[0]["n"]) if rows else 0


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--baseline":
        baseline = release_pair(sys.argv[2])[1]
        if not baseline:
            sys.exit(f"ERROR: {sys.argv[2]} has no baseline release (schema_on gives no previous release)")
        print(baseline)
        return
    if len(sys.argv) != 4:
        sys.exit("Usage: build-delta-manifest.py <release_date> <dataset_version> <output_path>\n"
                 "       build-delta-manifest.py --baseline <release_date>")
    release, version, out_path = sys.argv[1], sys.argv[2], sys.argv[3]
    ds = f"clinvar_{release.replace('-', '_')}_{version}"

    compare, baseline = release_pair(release)

    # Non-proposition tables: section is fixed by TABLE_SECTION.
    nonprop = [t for t in TABLE_SECTION if t not in PROP_TABLES]
    rows = bq_json(
        f"SELECT table_name, change_type, pk "
        f"FROM `{ds}.gkm_change_log` "
        f"WHERE table_name IN ({','.join(repr(t) for t in nonprop)})"
    )

    # Proposition tables: resolve each changed key to its section by row content.
    # A/U keys exist in the CURRENT tables; D keys exist only in the BASELINE tables.
    prop_in = ",".join(repr(t) for t in PROP_TABLES)
    cur_union = " UNION ALL ".join(
        f"SELECT key, value FROM `{ds}.{t}`" for t in PROP_TABLES)
    prop_sql = (
        f"SELECT cl.change_type, cl.pk, {PROP_SECTION_EXPR} AS section "
        f"FROM `{ds}.gkm_change_log` cl JOIN ({cur_union}) p ON p.key = cl.pk "
        f"WHERE cl.table_name IN ({prop_in}) AND cl.change_type IN ('A','U')"
    )
    if baseline:
        # The baseline release may use a DIFFERENT dataset version than the current
        # release (e.g. across a v2_5_0 -> v2_6_0 boundary), so resolve its actual
        # dataset name via schema_on rather than reusing the current `version`.
        bl = bq_json(f"SELECT schema_name AS ds FROM `clinvar_ingest.schema_on`(DATE '{baseline}')")
        base_ds = (bl[0]["ds"] if bl and bl[0].get("ds")
                   else f"clinvar_{baseline.replace('-', '_')}_{version}")
        base_union = " UNION ALL ".join(
            f"SELECT key, value FROM `{base_ds}.{t}`" for t in PROP_TABLES)
        prop_sql += (
            f" UNION ALL SELECT cl.change_type, cl.pk, {PROP_SECTION_EXPR} AS section "
            f"FROM `{ds}.gkm_change_log` cl JOIN ({base_union}) p ON p.key = cl.pk "
            f"WHERE cl.table_name IN ({prop_in}) AND cl.change_type = 'D'"
        )
    prop_rows = bq_json(prop_sql)

    pv = bq_json(f"SELECT ANY_VALUE(audit_stamp) AS a FROM `{ds}.gkm_pipeline_version`")
    pipeline_version = pv[0]["a"] if pv and pv[0].get("a") else None

    sections = {}
    for r in ([{"table_name": None, **pr} for pr in prop_rows] + rows):
        sec = r["section"] if r.get("section") else TABLE_SECTION[r["table_name"]]
        s = sections.setdefault(sec, {"added": 0, "updated": 0, "deleted": []})
        ct = r["change_type"]
        if ct == "A":
            s["added"] += 1
        elif ct == "U":
            s["updated"] += 1
        elif ct == "D":
            s["deleted"].append(r["pk"])

    # This release's change events, all adds (counted like any other section; an empty section is not listed).
    n_events = change_event_count(ds)
    if n_events:
        sections[CHANGE_EVENT_SECTION] = {"added": n_events, "updated": 0, "deleted": []}

    totals = {"A": 0, "U": 0, "D": 0}
    for s in sections.values():
        totals["A"] += s["added"]; totals["U"] += s["updated"]; totals["D"] += len(s["deleted"])

    manifest = {
        "release": release,
        "baseline_release": baseline,   # null only on the genuine first release
        "compare_release": compare,
        "pipeline_version": pipeline_version,
        "checkpoint_full": None,        # filled by the uploader from current R2 monthly state
        "sections": dict(sorted(sections.items())),
        "counts": totals,
    }
    with open(out_path, "w") as f:
        json.dump(manifest, f, indent=2, sort_keys=False)
    print(f"  wrote {out_path}: {totals}")


if __name__ == "__main__":
    main()
