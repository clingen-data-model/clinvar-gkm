# gkm_vrs coverage guard Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** `vrs-to-bq-table.sh` step 2 refuses to write a `gkm_vrs` that does not hold one row for each of the release's
`variation_identity` rows, so a changed-subset translation can never replace the whole table
([clinvar-ingest #317](https://github.com/clingen-data-model/clinvar-ingest/issues/317) item 5).

**Architecture:** Before either write (the incremental merge or the full replace), compute the rows the new `gkm_vrs`
would hold as a SQL query and compare its `variation_id`s with the release's `variation_identity` in one BigQuery
query: missing, extra and duplicated ids. Stop with a message, leaving `gkm_vrs` and the staging table untouched,
unless missing ≤ `MAX_BAD_RECORDS` (the load's own `--max_bad_records`) and extra = duplicates = 0.

**Tech Stack:** bash 3.2, `bq` CLI, pytest with fake `bq`/`gcloud` on PATH (the pattern of
`src/scripts/tests/test_check_cloud_vrsify.py`).

---

## Context

- `load_vrs_data` (`src/scripts/vrs-to-bq-table.sh:104-195`) stages `vi-final.jsonl.gz` into `<ds>.gkm_vrs_changed`,
  then merges it into a clone of the prior release's `gkm_vrs` when `staging_n == COUNT(variation_vrs_changed)`.
  Otherwise it falls through to a **full replace from staging**. If staging is a changed subset that missed the count
  (e.g. `--max_bad_records=2` skipped a row), `gkm_vrs` silently shrinks from ~4.7M rows to a few thousand.
- The invariant the guard checks held exactly for every release that has both tables (2026-10-31 to 2026-11-29):
  `COUNT(gkm_vrs) = COUNT(DISTINCT in.variation_id) = COUNT(variation_identity)`.
- Scope is the guard only. The load-mode signal (#317 item 3) waits for clinvar-gkm #328, which re-keys `gkm_vrs`
  by expression.

## Files

- Modify: `src/scripts/vrs-to-bq-table.sh` (config `MAX_BAD_RECORDS`; new `check_gkm_vrs_coverage`; calls in both
  branches of `load_vrs_data`)
- Create: `src/scripts/tests/test_vrs_to_bq_table.py`
- Modify: `docs/pipeline/vrs-processing.md` (the `gkm_vrs` load paragraph)

Run tests with:
`uv run --no-project --with pytest --with orjson python -m pytest -q src/scripts/tests/test_vrs_to_bq_table.py`

## Chunk 1: Guard

### Task 1: Tests with a fake bq

**Files:** Create `src/scripts/tests/test_vrs_to_bq_table.py`

The fake `bq` answers by matching the query text and logs every call. Env vars set each answer:
`FAKE_BASE_HAS_VRS` (`true`/`false`), `FAKE_STAGING_N`, `FAKE_CHANGED_N`, `FAKE_COVERAGE` (`missing,extra,dup`).
Write queries (`CREATE OR REPLACE`, `DELETE`) and `CALL`s succeed and are logged. The coverage answer is quoted
(`"0,0,0"`), as real `bq --format=csv` quotes a value holding commas; found by Step 4 below, not by the first fakes. The fake `gcloud` succeeds.
Run the script as `vrs-to-bq-table.sh 2026-11-29 2` (step 2, then step 3's procedure calls).

- [x] **Step 1: Write the tests**

Cases:

1. Full replace, staging covers the release (`FAKE_BASE_HAS_VRS=false`, coverage `0,0,0`) → exit 0; the log has
   `CLONE \`<ds>.gkm_vrs_changed\``.
2. Full replace, staging is a subset (`base=true`, staging 1000, changed 1002, coverage `4713190,0,0`) → exit ≠ 0;
   no `CREATE OR REPLACE TABLE \`<ds>.gkm_vrs\`` and no `DROP TABLE` in the log; output names the 4,713,190 missing
   variations and that `gkm_vrs` was not changed; no `CALL` (step 3 did not run).
3. Incremental, the merge covers the release (`base=true`, staging = changed = 1002, coverage `0,0,0`) → exit 0;
   log has the `DELETE`/`INSERT`; the coverage query reads the baseline (`<base>.gkm_vrs`) and staging, not the
   new `gkm_vrs`.
4. Incremental, the baseline is short (coverage `5000,0,0`) → exit ≠ 0; no `CLONE`, no `DELETE` in the log.
5. Tolerance: coverage `2,0,0` passes; `3,0,0` fails (parametrized, full-replace path).
6. Extra or duplicate ids fail: `0,1,0` and `0,0,1` (parametrized).

- [x] **Step 2: Run them; expect all but the `2,0,0` case to FAIL** (today's script has no check, so even the
  passing loads fail the "a coverage query ran" assertions)

### Task 2: `check_gkm_vrs_coverage`

**Files:** Modify `src/scripts/vrs-to-bq-table.sh`

- [x] **Step 1: Add the config and the function**

```bash
# The gkm_vrs load skips up to this many unparseable rows (bq load --max_bad_records);
# check_gkm_vrs_coverage allows the same number of missing variations.
MAX_BAD_RECORDS=2
```

```bash
# check_gkm_vrs_coverage <dataset_id> <description> <rows_sql>
# Fails unless <rows_sql> (a query returning one variation_id per row) holds each of the
# release's variation_identity variation_ids exactly once, allowing up to MAX_BAD_RECORDS
# missing (rows the load skipped). Run before writing gkm_vrs, so a translation of only the
# changed variations can never replace the whole table (clinvar-ingest #317 item 5).
check_gkm_vrs_coverage() {
  local dataset_id=$1 description=$2 rows_sql=$3 result missing extra dup
  result=$(bq --project_id="$PROJECT_ID" query --use_legacy_sql=false --format=csv --quiet \
    "WITH v AS (SELECT DISTINCT variation_id FROM \`${dataset_id}.variation_identity\`),
          t AS (SELECT variation_id, COUNT(*) AS n FROM (${rows_sql}) GROUP BY variation_id)
     SELECT FORMAT('%d,%d,%d', COUNTIF(t.variation_id IS NULL), COUNTIF(v.variation_id IS NULL), COUNTIF(t.n > 1))
     FROM v FULL JOIN t ON t.variation_id = v.variation_id" | tail -n 1 | tr -d '[:space:]"') || return 1
  # bq's CSV output quotes the value ("0,0,0") because it holds commas; the tr above drops the quotes.
  IFS=, read -r missing extra dup <<<"$result"
  if ! [[ "$missing" =~ ^[0-9]+$ && "$extra" =~ ^[0-9]+$ && "$dup" =~ ^[0-9]+$ ]] \
      || (( missing > MAX_BAD_RECORDS || extra > 0 || dup > 0 )); then
    echo "❌ ${description} does not cover ${dataset_id}.variation_identity:" \
      "${missing:-?} variations missing (up to ${MAX_BAD_RECORDS} allowed), ${extra:-?} not in it, ${dup:-?} duplicated." >&2
    echo "   gkm_vrs was not changed; the staging table is kept for inspection." >&2
    return 1
  fi
  echo "  - Coverage: ${description} covers variation_identity (${missing} missing)"
}
```

- [x] **Step 2: Call it before each write**

Use `--max_bad_records="$MAX_BAD_RECORDS"` in the staging load. In the incremental branch, before the seed:

```bash
    check_gkm_vrs_coverage "$dataset_id" "The baseline ${base_dataset}.${TABLE_ID} merged with this release's changes" \
      "SELECT \`in\`.variation_id FROM \`${base_dataset}.${TABLE_ID}\`
         WHERE \`in\`.variation_id NOT IN (
           SELECT variation_id FROM \`${dataset_id}.variation_vrs_changed\`
           UNION DISTINCT SELECT variation_id FROM \`${dataset_id}.variation_vrs_removed\`)
       UNION ALL SELECT \`in\`.variation_id FROM \`${staging}\`" || return 1
```

In the full branch, before the `CLONE`:

```bash
  check_gkm_vrs_coverage "$dataset_id" "The staged translation ${staging}" \
    "SELECT \`in\`.variation_id FROM \`${staging}\`" || return 1
```

- [x] **Step 3: Run the tests; expect all PASS.** Also `bash -n` and `shellcheck src/scripts/vrs-to-bq-table.sh`.

- [x] **Step 4: Read-only check against real data.** Run the coverage query by hand for `clinvar_2026_11_29_v2_7_1`
  with `rows_sql` = its `gkm_vrs` → expect `0,0,0`.

### Task 3: Docs and commit

- [x] **Step 1:** In `docs/pipeline/vrs-processing.md`, after "It **self-corrects to a full `--replace`** …", add that
  before either write the load checks the result would hold each `variation_identity` row once (up to
  `MAX_BAD_RECORDS` missing), and otherwise stops without changing `gkm_vrs`. `zensical build --strict` and
  `check-site-links.py` pass.
- [x] **Step 2:** Commit (no Claude attribution in this repo) and open a PR referencing clinvar-ingest #317 item 5.
