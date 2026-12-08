-- after a new clinvar release dataset is fully ingested do the 
-- following steps to get the GKS files created
-- 
-- 1. ask Kyle to vrsify the gs://clinvar-gkm/YYYY-MM-DD/dev/vi.jsonl.gz file

-- 2. transform the vrs locations to vi compatible form for bigquery processing
--    below by running the gh:clinvar-gkm/src/gks-procs/vrs-to-bq-table.sh
--    which will alter the location start/end arrays to denormalized columns
--    for inner/outer start/end attributes in order to be importable to BQ
--    and it will import them into the BQ dataset as table 'gkm_vrs'

-- 3. run the following procedures below (change date arg if not the most recent release)
-- CALL `clinvar_ingest.gkm_catvar_proc`(CURRENT_DATE(), FALSE);
-- CALL `clinvar_ingest.gkm_scv_condition_proc`(CURRENT_DATE(), FALSE);
-- CALL `clinvar_ingest.gkm_scv_statement_proc`(CURRENT_DATE(), FALSE);

-- 4. export the gks files to gcs by runing gh:clinvar-gkm/src/gks-procs/export-gks-files-to-gcs.sh
--    by default add these files to the gs://clingen-public/clinvar-gkm/* bucket
--    with the new filename clinvar_gkm_(*)_YYYY_MM_DD_v9_9_8.jsonl.gz where
--    (*) is the name of one of the 3 files.


-- Appendix. UNDER DEVELOPMENT
-- below is a work in progress to get the VCV gks data building
-- CALL `clinvar_ingest.gkm_vcv_level_one_proc`(CURRENT_DATE());






# Dataset Diff (snapshot-to-snapshot delta tool)

Order-independent delta between two ClinVar release snapshots, used to identify
`new` / `removed` / `exact_match` / `modified` records per table. See
[`dataset-diff.md`](./dataset-diff.md) for design and usage details.

These are deployed manually into the `clinvar_ingest` dataset (like the other
procs here). Deploy the UDFs first, then the procedures:

```bash
bq query --use_legacy_sql=false < src/procedures/dataset-diff-func.sql       # UDFs: canonicalize_json, json_changed_keys
bq query --use_legacy_sql=false < src/procedures/dataset-diff-proc.sql       # clinvar_ingest.dataset_diff (one table)
bq query --use_legacy_sql=false < src/procedures/dataset-diff-required-proc.sql   # clinvar_ingest.dataset_diff_required (consumed tables only)
bq query --use_legacy_sql=false < src/procedures/dataset-diff-on-proc.sql    # clinvar_ingest.dataset_diff_on (by on_date)
```

Diff one table, or all tables between a baseline (older) and compare (newer) snapshot:

```sql
CALL `clinvar_ingest.dataset_diff_required`('clinvar_2026_07_15_v2_5_0', 'clinvar_2026_07_20_v2_5_0');
```

Or by release date — `dataset_diff_on` resolves the compare snapshot and the nearest
existing prior snapshot automatically (falls back to a warning on the first release):

```sql
CALL `clinvar_ingest.dataset_diff_on`(CURRENT_DATE());
```

Each call writes `<compare_schema>.diff_<table>` into the compare snapshot's own dataset.

# How to build the GKS SCV Statements from a ClinVar Dataset
The example steps below show how to build the GKS SCV Statements
for the `clinvar_2025_03_23_v2_3_1` dataset in the `ClinGen Dev` GCP project

> **STEPS 1–3 now run in clinvar-ingest (pipeline v2.7.0+), not here.** For every release, the
> clinvar-ingest stored procedures job calls `dataset_diff_on` (`dataset-diff-on-proc.sql`),
> the full `variation_identity` (`variation-identity-proc.sql`, see ADR 0016) and `variation_vrs_changed`
> (`variation-vrs-changed-proc.sql`), exports the changed rows to `vi.jsonl.gz`, and its
> `clinvar-ingest-vrsify` Cloud Run job translates them with vrs-python. `src/scripts/run-release.sh`
> runs none of them; it starts by checking that translation (`check-cloud-vrsify.sh`). The SQL stays
> in this repository for now; moving it to clinvar-ingest is a planned cross-repo follow-up. The
> by-hand notes below are kept for reference.

## STEP 1
From BQ Console (NOTE: this example assumes CURRENT_DATE() will resolve to the 2025-03-23 clinvar release)

**Full rebuild** — what clinvar-ingest runs for every release
([ADR 0016](../../docs/decisions/0016-variation-identity-full-rebuild.md)):

```
CALL `clinvar_ingest.variation_identity`(CURRENT_DATE(), FALSE);
```

**Incremental** — still deployed, but no pipeline step calls it. It carries the unchanged
variations forward from the prior release and re-parses only the changed set:

```
CALL `clinvar_ingest.variation_identity_incremental`(CURRENT_DATE(), FALSE);
```

> **Incremental `variation_identity` (not used by the pipeline; see [dataset-diff.md](./dataset-diff.md) and
> `superpowers/plans/2026-08-05-incremental-variation-identity-v2.md`):**
> `variation_identity_incremental` re-runs the heavy per-variation content parsing
> (`parseSequenceLocations` / `parseHGVS` / `parseXRefs` / SPDI) only for the variations
> changed since the prior release (`diff_variation` new|modified ∪ the copy-number CAV/CA
> cascade), carries the rest forward, and UNION-CTAS-merges the four outputs. `mappings` is
> recomputed globally from the merged `variation_xref`. Measured **~7.5× slot-time / ~2.1×
> bytes** per weekly release; the full-vs-incremental oracle is byte-identical (0 canonical
> diffs across all four tables) only while the transform is unchanged.
>
> - **Fallback guard (automatic):** if the baseline release, its four output tables, or the
>   current release's `diff_*` driver tables are missing, `variation_identity_incremental`
>   falls back to a full rebuild — the full path is always correct.
> - **Version-invalidation (operator-asserted):** carry-forward assumes the prior release
>   was built by the **same** `variation_identity` transform. **After any change to this
>   proc, run the full `variation_identity` once** on the next release to reseed; resume
>   `_incremental` afterward. (The guard cannot detect a transform change on its own.)
> - This gap is why clinvar-ingest runs the full rebuild instead (ADR 0016): after the
>   2026-10-18 ordering change, six incremental weeks left 6,033 `variation_hgvs` rows with
>   their `expr` arrays in the old order, and nothing reported it.

## STEP 2
From a terminal, extract `variation_identity` to `gs://clinvar-gkm/<date>/dev/vi.jsonl.gz`.
Default is **incremental** — only the variations whose `variation_identity` changed since
the prior release are exported (the rest are carried forward in STEP 4):

```
./src/scripts/export-vi-table-to-gcs.sh 2025-03-23          # incremental (default)
./src/scripts/export-vi-table-to-gcs.sh 2025-03-23 --full   # whole table (first release / version bump)
```

(clinvar-ingest now writes this export itself; `export-vi-table-to-gcs.sh` is kept only as the manual
recovery its error message names when that export fails.)

> **Incremental vrsify (the real win — Tasks 1–3 implemented + verified in clingen-dev):**
> - **STEP 2** (`export-vi-table-to-gcs.sh`) computes `variation_vrs_changed` (diff of
>   `variation_identity` vs the prior release) and extracts only that set to `vi.jsonl.gz`.
> - **STEP 3** runs vrs-python on only those (~14K vs 4.5M for a typical weekly release).
> - **gkm_vrs load** (`vrs-to-bq-table.sh`, `INCREMENTAL=true` default) carries the prior
>   release's `gkm_vrs` forward (CLONE) for unchanged variations and merges in the new
>   vrs-python output for changed ones (keyed on `in.variation_id`), instead of `--replace`.
>   It self-corrects to a full replace when the staged rows are not the changed subset.
>
> Because VRS normalization is per-variation (no cross-variation dependency), diffing
> `variation_identity` between releases is a clean, correct driver for this. This is
> where the ~100x payload reduction lands. **Version-invalidation:** run the extract with
> `--full` and the load with `INCREMENTAL=false` after any vrs-python change (carried-forward
> results assume the same normalizer). A `variation_identity` transform change needs no flag:
> `variation_identity` is rebuilt in full, so every row it changes is exported.

## STEP 3

clinvar-ingest's `clinvar-ingest-vrsify` Cloud Run job translates `vi.jsonl.gz` into
`vi-vrs-python.jsonl.gz` (+ `vi-vrs-python.provenance.json`) beside it; see
`docs/pipeline/vrs-processing.md`.

## STEP 4

run the bash script in the clinvar-ingest-bq-tools github project below
after editing it to ingest the correct bucket name and project

```
clinvar-ingest-bq-tools/gks-procs/create_gkm_vrs_table.sh
``` 

This script will create the `gkm_vrs` table in the `clinvar_2025_03_23_v2_3_1` dataset

verify in the bq console with the following:

```
select * from `clingen-dev.clinvar_2025_03_23_v2_3_1.gkm_vrs` limit 100
```

## STEP 5 
From the BQ console

```
-- create the catvar entries and all the upstream supporting tables
CALL `clinvar_ingest.gkm_catvar_proc`(CURRENT_DATE(), FALSE);

-- create the conditions, traits, condition mappings, and condition sets
CALL `clinvar_ingest.gkm_scv_condition_proc`(CURRENT_DATE(), FALSE);

-- create the scv records, propositions, and final statement records (gkm_dict_scv)
CALL `clinvar_ingest.gkm_scv_statement_proc`(CURRENT_DATE(), FALSE);

-- aggregate into VCV and RCV statements (gkm_dict_vcv, gkm_dict_rcv)
CALL `clinvar_ingest.gkm_vcv_proc`(CURRENT_DATE(), FALSE);
CALL `clinvar_ingest.gkm_vcv_statement_proc`(CURRENT_DATE(), FALSE);
CALL `clinvar_ingest.gkm_rcv_proc`(CURRENT_DATE(), FALSE);
CALL `clinvar_ingest.gkm_rcv_statement_proc`(CURRENT_DATE(), FALSE);

-- NOTE: gkm_json_proc is retired. Its inlined-render tables were never published;
-- the gkm_dict_* tables are the product and are assembled directly at export time.

-- the release's A/U/D change log, its change events (1.3.0: gkm_change_event, the line's
-- changeEvent section; after the change log), and the delta payloads (delta_gkm_*)
CALL `clinvar_ingest.gkm_change_log`(CURRENT_DATE());
CALL `clinvar_ingest.gkm_change_events`(CURRENT_DATE());
CALL `clinvar_ingest.gkm_delta_build`(CURRENT_DATE());

```



