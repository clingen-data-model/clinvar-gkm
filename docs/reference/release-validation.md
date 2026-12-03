# Release Validation

Every release is gated before any file is published. The gates check the BigQuery tables the bundles are
exported from, the real staged bundles themselves, and the Parquet dataset derived from them. A release is
published only when every gate passes. This page lists the gates and the results of each release, newest first.

The step-by-step procedures, with the exact commands, are the
[1.3.0 release runbook](https://github.com/clingen-data-model/clinvar-gkm/blob/main/superpowers/plans/2026-11-25-1.3.0-release-runbook.md),
the
[1.2.0 release runbook](https://github.com/clingen-data-model/clinvar-gkm/blob/main/superpowers/plans/2026-11-18-1.2.0-release-runbook.md)
and the
[1.1.0 rebuild runbook](https://github.com/clingen-data-model/clinvar-gkm/blob/main/superpowers/plans/2026-10-20-1.1.0-rebuild-runbook.md).
The changes these gates verified are listed in the changelog: [1.3.0](changelog.md#130), [1.2.0](changelog.md#120),
[1.1.0](changelog.md#110).

---

## Gates

| Gate | What it checks | Scope |
| --- | --- | --- |
| **Profile codings in the lookup** | `check-clinsig-lookup.sh`, before anything is built: the shared lookup `clinvar_ingest.clinvar_clinsig_types` carries the codings the [SCV statement profiles](../profiles/community-profiles.md) require: lower-case codes, `tier i` … `tier iv` under `AMP/ASCO/CAP Guidelines, 2017`, the VUS sub-tiers under `ACMG/AMP/CAP/ClinGen SVCv4.0` with a strength, and no retired system name | Every release (from 1.3.0) |
| **Profile codings in the build** | `check-scv-codings.sh`, before anything is exported: no SCV and no VCV or RCV aggregate has an old code, no SCV strength is coded in another system than its classification, and every somatic clinical impact SCV, and no other, has a tier name on its coding | Every release and the release its delta is built against; every dataset a monthly is re-exported from (from 1.3.0) |
| **Proposition structure and reference integrity** | `validate-proposition-conformance.sh`: every proposition has the structure its type requires, and every statement and evidence-line pointer names the section its proposition is in — no old-section, unparsed, dangling, misrouted or bare reference | Every dataset |
| **Expected difference** | Every row that differs from a snapshot taken before the rebuild is joined on its primary key and classified; each class of change must be attributed to a fix shipped in the release | Every dataset that existed before the rebuild |
| **Delta reconstruction** | `oracle-delta-reconstruction.sh`: the baseline release minus the delta's deletes plus the delta's records equals the next release, compared on all 21 bundle tables. From 1.3.0 it compares `gkm_dict_condition_set` with the export's filter (sets of two or more members), as the change log does | Every consecutive pair of releases |
| **Bundle replay** | `run-release.sh` step 3, after the delta and the weekly full are built with `--no-upload`: `replay-bundle.py` applies the staged delta to the previous weekly full, and the result must equal the staged weekly full, record for record. It checks the published files themselves, so it catches a change log that differs from what the export writes, as the `conditionSet` counts did before 1.3.0 (below). Skipped, with a message, for a `--bootstrap-monthly` release and when no previous weekly full is available | Every release (from 1.3.0) |
| **Strict schema validation** | `validate-bundle.sh`, with [jsonschema-rs](https://pypi.org/project/jsonschema-rs/) and a registry holding the repo's `schema/` tree (the ClinVar-GKM schemas and the GA4GH schemas they reference), validates every record of the real staged bundle, verbatim, against the bundle schema (Draft 2020-12). From 1.3.0 `release-gkm.sh` and `release-gkm-delta.sh` also pass `--release`, `--kind` and, for a delta, `--baseline-release`, and the bundle's [root fields](../output-reference/overview.md#bundle-root) must be present and equal to them; `r2_layout.py patch-manifest` then checks them against the delta manifest. A failure stops the release before upload | Every full bundle and every delta (from 1.2.0; see below) |
| **Official toolkit cross-check** | The official GA4GH gkm-toolkit's `validate_bundle_schema` (`ga4gh.gkm` 0.4.0, python-jsonschema) validates a stratified 1% sample of the line's first full bundle (`sample-bundle.py`: at least 3,000 records of every section, spread over the section, copied verbatim). The tests also require both engines to name the same failing records in bundles with planted violations, including inside the layered `variation`, `vcv` and `scv` profiles | Each version release |
| **Structural check** | `schema_version`, section order, one well-formed record per line, and per-section record counts equal to the BigQuery tables | Every other full bundle |
| **No null or empty values** | No field anywhere carries `null`, `""`, `[]` or `{}`, except the null bound of a VRS `Range`, which VRS uses for an open-ended coordinate, and the empty `sequence` of a deletion's VRS `ReferenceLengthExpression` (`length` 0) | Every staged bundle |
| **Bundle ↔ Parquet** | Per-section record counts, ids in both directions, and a sampled comparison of each row's `data` with the bundle record | The Parquet dataset against the full bundle of the release it was built from |

**1.1.0: the official toolkit on every record.** In 1.1.0 the gkm-toolkit validated the 2026-06-27 full and
the 16 deltas. Each later full bundle equals the first full plus the deltas after it, which the
delta-reconstruction gate proves, so those 17 files contain every distinct record that 1.1.0 publishes. The other
fulls got the structural check.

**From 1.2.0: jsonschema-rs on every record of every bundle.** `run-release.sh` builds each release's delta and
weekly full and validates every record of both with `validate-bundle.sh` before anything is uploaded; a failure
stops the release. The engine is jsonschema-rs: the same bundle schema, registry and per-record documents as the
toolkit, and the same Draft 2020-12 check (the toolkit's `validate_bundle_schema` adds no checks of its own). It
takes about 15 minutes on a full bundle. The toolkit takes about 17 hours on 64 cores for a 1.2.0 full, about
3.6 times as long as for 1.1.0: the 1.2.0 profiles close each ClinVar record type with `unevaluatedProperties`
over layered `allOf`/`$ref` schemas (71 uses, against 27 in 1.1.0), and python-jsonschema re-evaluates every
layer to apply it, where jsonschema-rs does not. So the toolkit now cross-checks a sample at each version release
(see the table), and the engine tests require both engines to fail the same records.

---

## 1.3.0 Results

1.3.0 rebuilt the 2026-10-31 dataset in full with the 1.3.0 procedures and published the new line `v1/1.3/` from
it: the checkpoint monthly `clinvar-gkm_2026-11` (built from 2026-10-31), then a delta for each November release,
2026-11-08 to 2026-11-29, each rebuilt in full with the 1.3.0 procedures. The 1.2-built tables of 2026-10-31 to
2026-11-22 were copied before the rebuild, for the expected-difference gate and for rollback.

| Gate | Result |
| --- | --- |
| Profile codings in the lookup | **PASS**: `check-clinsig-lookup.sh` on `clinvar_ingest.clinvar_clinsig_types` after the 1.3.0 lookup was applied (8 rows recoded) |
| Profile codings in the build | **PASS** on 2026-10-31: `old_codes=0 strength_system=0 tier_name=0 aggregate_old_codes=0` |
| Proposition structure and reference integrity | **PASS** on 2026-10-31: every `*_BAD` column is 0, and every reference field is a `#/` pointer |
| Expected difference | **PASS**, as the recode gate: `recode-1-3-0.py` recoded 12,119 records of the published 1.2 monthly 2026-11 (← 2026-10-31), and `compare-recoded.py` found 0 differences, in all 20 sections, between it and the staged 1.3 full with the 1.3.0 additions (root fields, `changeEvent`, the VCV and RCV version extensions and `contributions`) removed. So the 1.3.0 procedures change nothing but the 1.3.0 codings and additions. `variation` is equal record for record (4,708,791), so no VRS id changed |
| Change events at the checkpoint | **PASS**: 2026-10-31's `gkm_change_event` has 0 rows and the description `ClinVar-GKM change events of line v1/1.3`; the staged full has no `changeEvent` section |
| VCV and RCV versions and dates | **PASS**: every VCV and RCV record has its version extension (strict validation requires it). Spot-checked against ClinVar: VCV000012582 version 69 (15 statements) has `created` 2014-11-22 and `evaluated` per statement type (germline 2026-01-23, somatic clinical impact 2025-04-08, oncogenicity 2025-03-04), and no `updated`; RCV003761969 version 4 has `evaluated` 2025-06-19, the latest of its submissions' dates |
| Strict schema validation | **PASS**, `failing: 0`, jsonschema-rs 0.61.1 on every record of the 2026-10-31 full (91,854,927 records, 1,663 s), with root `schema_version` 1.3.0, `release` 2026-10-31, `line` v1/1.3, `kind` full |
| Official toolkit cross-check | **PASS**, `failing: 0`: the stratified 1% sample of the 2026-10-31 full, 940,700 records in 20 sections (2,830 s) |
| Structural check | The validation run checked `schema_version` 1.3.0 against the schema's constant and counted the records of all 20 sections |
| Community profile counts | Only the documented differences: see [Community Profiles](../profiles/community-profiles.md) for the counts of the 2026-11 monthly |
| Bundle ↔ Parquet | `gkm-bundle-parquet` 2.0.0 compiled the 1% sample: 22 tables, `verify` 0 differences; `classification.primaryCoding.name` holds the tier names, `vcv` and `rcv` have `contributions`, and `root_values` has `kind`, `line` and `release` |
| Delta reconstruction | **PASS** on all four November pairs, `0,0,0` on all 21 tables: 2026-10-31 → 2026-11-08 (across the ClinVar ingest versions `v2_6_1` → `v2_7_0`), 2026-11-08 → 2026-11-15 (`v2_7_0` → `v2_7_1`), 2026-11-15 → 2026-11-22 and 2026-11-22 → 2026-11-29 |
| Strict schema validation of the deltas and weekly fulls | **PASS**, `failing: 0`, jsonschema-rs 0.61.1 on every record, with the root release metadata checked: the deltas of 2026-11-08 (2,704,484 records), 2026-11-15 (62,343), 2026-11-22 (63,885) and 2026-11-29 (9,968), and the weekly fulls of 2026-11-08 (92,890,357), 2026-11-15 (92,921,656), 2026-11-22 (92,952,945) and 2026-11-29 (92,959,771) |
| Bundle replay | **PASS** for every delta: the previous full of the line plus the delta replays to the staged weekly full, record for record in all 21 sections: 2026-11-08 onto the checkpoint monthly (92,890,357 records equal), then 2026-11-15 (92,921,656), 2026-11-22 (92,952,945) and 2026-11-29 (92,959,771) each onto the weekly full before it. The deltas' `baseline_release` chain 2026-10-31 → 2026-11-08 → 2026-11-15 → 2026-11-22 → 2026-11-29 |
| Change events | **PASS**: each full holds every event of the line since the checkpoint (2026-11-08: 924,782; 2026-11-15: 948,053; 2026-11-22: 962,770; 2026-11-29: 965,623), and each delta adds exactly its own release's events (23,271, 14,717 and 2,853 after 2026-11-08). On 2026-11-08, the 167,758 VCV accessions with a `versioned` event are all among ClinVar's own 167,789 VCV version changes of that release |
| Comparison with 1.2 | The published 1.2 weekly fulls of 2026-11-08, 2026-11-15 and 2026-11-22, recoded with `recode-1-3-0.py`, were compared with the 1.3 weekly fulls of the same releases (`compare-recoded.py`, the 1.3.0 additions removed). Every section is equal except 7 `variation` records, the same 7 in each week (`clinvar:5038371`, `5038389`, `5041983`, `5041992`, `5041995`, `5042007`, `5042017`): variations that VRS cannot translate (intronic or uncertain-range HGVS), whose note on why changed wording, for example `Unable to find classification for: …` became `not translated: non-genomic expression: …`. The 1.3 rebuild took these rows from a later VRS translation run. No VRS id changed |
| Published Parquet | **PASS**: `gkm-bundle-parquet` 2.0.0 built the 1.3 Parquet set from the published 2026-11-29 weekly full (sha256 equal to its sidecar) on a GCP VM (4,841 s, peak 44.9 GiB): 22 tables, 4.75 GB. `verify --bundle-recompute` and `verify --roundtrip` passed, every file's sha256 was equal after the transfer, and the manifest merge check passed before the upload to `v1/1.3/parquet/` |
| The 2026-12 monthly | ClinVar posted its December monthly on 2026-12-03 at 00:08, while the 1.3 line was being published, so the 2026-12 monthly (← 2026-11-29) was published with it: `failing: 0` on 92,959,771 records, the same record count as the 2026-11-29 weekly full |

---

## 1.2.0 Results

1.2.0 built 3 BigQuery datasets with the 1.2.0 procedures (2026-10-31, 2026-11-08 and 2026-11-15) and published the
new line `v1/1.2/`: the checkpoint monthly `clinvar-gkm_2026-11` (built from 2026-10-31), the weekly full bundles
and deltas of 2026-11-08 and 2026-11-15, and a Parquet dataset built from 2026-11-15. The 1.2.0 runbook gated each
release with delta reconstruction, jsonschema-rs on every record, the toolkit cross-check and the Parquet checks;
the other gates are marked below.

| Gate | Result |
| --- | --- |
| Proposition structure and reference integrity | **Not run** as a separate gate for 1.2.0 |
| Expected difference | **Not run** for 1.2.0. The 1.2.0 changes to VCV and RCV records are described in the [changelog](changelog.md#120) |
| Delta reconstruction | **PASS** on both published pairs, `0,0,0` on all 21 tables: 2026-10-31 → 2026-11-08 (across the ClinVar ingest versions `v2_6_1` → `v2_7_0`) and 2026-11-08 → 2026-11-15. The pair 2026-10-24 → 2026-10-31 spans the change of procedures (1.1.0 → 1.2.0) and is not a published 1.2 delta |
| Strict schema validation | **PASS**, `failing: 0`, jsonschema-rs 0.61.1 on every record: the 2026-11 monthly (91,854,927 records), the 2026-11-08 weekly full (91,965,575), the 2026-11-15 weekly full (91,973,603) and the 2026-11-15 delta (39,062). The 2026-11-08 delta (1,779,702 records) was validated with the toolkit engine instead: `failing: 0` |
| Official toolkit cross-check | **PASS**, `failing: 0`: the stratified 1% sample of the 2026-11 monthly, 940,700 records in 20 sections (1,771 s), and the whole 2026-11-08 delta (above) |
| Structural check | Each validation run checked `schema_version` 1.2.0 against the schema's constant and counted the records of every section. No separate comparison with the BigQuery counts was run |
| No null or empty values | **28 records found** in the 2026-11 monthly (91,854,927 records); none in the 2026-11-08 and 2026-11-15 deltas (1,779,702 and 39,062). Scanned on 2026-11-23 from the published files. In those 28 SCVs, the `submittedCondition` extension's `original_medgen_match` has an empty `name` (a MedGen id with no name; 27 at the top level, 1 inside `concepts`). The schema allows it, so schema validation passes; removing it is a [follow-up](#120-follow-ups). The deltas also hold 84 deletions whose `ReferenceLengthExpression` has an empty `sequence` (allowed, above). Each weekly full is the monthly plus the deltas before it, so it holds at most these 28 |
| Bundle ↔ Parquet | **PASS** for 2026-11-08 and 2026-11-15, with `gkm-bundle-parquet` 2.0.0: `verify --bundle-recompute` (0 groups differ) and `verify --roundtrip` (identical) against the full bundle, 20 tables whose rows equal the bundle's records (91,965,575 and 91,973,603). The published set is 2026-11-15's |

A delta's manifest counts the condition sets its change log records, including single-member sets, which the
export drops (the 2026-11-15 delta's manifest counts 149 `conditionSet` records, the bundle holds 138). From 1.3.0
the change log uses the export's filter, so the counts equal the bundle's records, and the bundle replay gate
checks every release. This doesn't
affect the bundles: replaying the 2026-11 monthly and both deltas gives the 2026-11-15 weekly full exactly, in all
20 sections, and replaying 2026-11-08 + the 2026-11-15 delta gives it exactly in `conditionSet`.

### Follow-ups { #120-follow-ups }

- **Empty MedGen name.** The export should leave out an empty `original_medgen_match.name` in the
  `submittedCondition` extension (28 SCVs in the 2026-11 monthly), so the no-empty-values rule holds again.
- **Gates not run for 1.2.0.** Proposition structure and reference integrity, and the expected-difference
  comparison, weren't run; the next release runbook should run them, or say why they no longer apply.

No stamped validation reports are attached to the 1.2.0 GitHub Release.

---

## 1.1.0 Results

1.1.0 rebuilt 17 BigQuery datasets, 2026-06-27 through 2026-10-18, and staged 4 monthly full bundles, 3 weekly
full bundles, 16 deltas and one Parquet dataset built from 2026-10-18.

| Gate | Result |
| --- | --- |
| Proposition structure and reference integrity | **PASS** on 17/17 datasets |
| Expected difference | **PASS** on 16/16 datasets: every difference attributed to a shipped fix |
| Delta reconstruction | **PASS** on 16/16 pairs, `0,0,0` (no missing, extra or differing rows) on all 21 tables, including the cross-version pair 2026-08-22 → 2026-08-29 |
| Strict GA4GH validation | **PASS**, `failing: 0`: the 2026-06-27 full (86,810,319 records), all 16 deltas and the 2026-10-18 weekly full (91,491,982 records), every section |
| Structural check | **PASS** on the other 5 full bundles (2026-08-04, 2026-08-29, 2026-09-28, 2026-10-04, 2026-10-11): `schema_version` 1.1.0, section order, well-formed records, and per-section counts equal to BigQuery |
| No null or empty values | **PASS** on all 4 monthly and 3 weekly full bundles and the 16 deltas |
| Bundle ↔ Parquet | **PASS** for 2026-10-18: all 20 sections have equal counts and ids (0 in the bundle only, 0 in Parquet only); 183,368 sampled records' `data` equal |


### Verification reports

The strict GA4GH validation of the published files produces a stamped report for each file. Each report records:

- the UTC run time;
- the tool and schema versions;
- the file's published URL and the sha256 of the bytes validated, checked against the published `.sha256`;
- per section, the records and failures and the schema those records are validated against;
- every check, and any warnings.

The 1.1.0 reports are attached to the [1.1.0 GitHub Release](https://github.com/clingen-data-model/clinvar-gkm/releases/tag/1.1.0):

| File | Result | Report |
| --- | --- | --- |
| `weekly/clinvar-gkm_2026-1018.json.gz` (the newest full bundle) | **PASS**: 91,491,982 records in 20 sections, 0 failing | [Markdown](https://github.com/clingen-data-model/clinvar-gkm/releases/download/1.1.0/clinvar-gkm_2026-1018.validation.md) · [JSON](https://github.com/clingen-data-model/clinvar-gkm/releases/download/1.1.0/clinvar-gkm_2026-1018.validation.json) |
| `deltas/clinvar-gkm-delta_2026-1018.json.gz` | **PASS**: 215,170 records in 15 sections, 0 failing | [Markdown](https://github.com/clingen-data-model/clinvar-gkm/releases/download/1.1.0/clinvar-gkm-delta_2026-1018.validation.md) · [JSON](https://github.com/clingen-data-model/clinvar-gkm/releases/download/1.1.0/clinvar-gkm-delta_2026-1018.validation.json) |

Reports for the other full bundles and deltas will be added as they are produced. The report option is being
contributed to the GA4GH GKM Toolkit ([ga4gh/gkm-starter-kit#128](https://github.com/ga4gh/gkm-starter-kit/pull/128)).
