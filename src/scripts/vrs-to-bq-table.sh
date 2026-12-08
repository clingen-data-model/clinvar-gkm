#!/bin/bash
#
# This script integrates three processes into a single pipeline:
# 1. Executes a Google Cloud Run job to transform a JSONL file.
# 2. Loads the output of that job from GCS into a BigQuery table.
# 3. Executes a series of BigQuery stored procedures to process the new data.
#
# Export & publish (GCS bundle + Parquet + R2 upload) is handled separately by
# release-gkm.sh, not here. run-release.sh runs this script as its step 2 and then
# release-gkm.sh.
#
# USAGE:
#   ./vrs-to-bq-table.sh <YYYY-MM-DD> [start_step]
#
# ARGUMENTS:
#   release_date  (Required) The ClinVar release date to process (YYYY-MM-DD).
#   start_step    (Optional) The step number (1-3) to start execution from.
#                 Defaults to 1 if not provided.
#                 - 1: Cloud Run Job
#                 - 2: BigQuery Load
#                 - 3: BigQuery Procedures
#
# The script performs all designated steps for the single given release date.

# --- SCRIPT SETUP ---
# Exit immediately if a command exits with a non-zero status.
set -o errexit
# Treat unset variables as an error.
set -o nounset
# Pipelines fail if any command in the pipe fails.
set -o pipefail

# --- CONFIGURATION ---
# Please set the variables below before running.

# Google Cloud Project ID
PROJECT_ID='clingen-dev'
# Force gcloud/bq to default to the same project. Otherwise the bq wrapper prepends
# gcloud's core/project as a first --project_id ahead of our --project_id, and if they
# differ (e.g. a stray clingen-cvc-dev default) the client can hang polling job status
# against the wrong project. Keeping them identical avoids that.
export CLOUDSDK_CORE_PROJECT="${PROJECT_ID}"
# GCS Bucket for intermediate and final files
BUCKET_NAME='clinvar-gkm'

# Incremental gkm_vrs load: carry the prior release's gkm_vrs forward and merge in
# only the changed variations (clinvar-ingest exports and translates only the changed
# set, so vi-final.jsonl.gz holds only the changed set). Falls
# back to a full --replace load automatically when no baseline gkm_vrs exists.
# Set INCREMENTAL=false for a full --replace load (e.g. after a vrs-python or
# variation_identity transform version change, which invalidates carry-forward).
INCREMENTAL="${INCREMENTAL:-true}"

# Set GKS_FULL=true to force the FULL wrappers for the incremental gks procs
# (gkm_catvar / gkm_scv_condition / gkm_scv_statement) instead of the incremental
# wrappers, this run only (e.g. propagated from run-release.sh's --full-procs flag). Defaults
# to false so standalone runs of this script are unaffected and stay incremental
# (each incremental wrapper self-guards + falls back to full when needed anyway).
GKS_FULL="${GKS_FULL:-false}"

# Cloud Run Job Configuration
GCLOUD_JOB_NAME='vrs-to-vi-location-transformer'
GCLOUD_JOB_REGION='us-east1'

# BigQuery Load Configuration
TABLE_ID='gkm_vrs'
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCHEMA_FILE_PATH="${SCRIPT_DIR}/../../schemas/vrs_output_2_0_1.schema.json"
# The gkm_vrs load skips up to this many unparseable rows (bq load --max_bad_records);
# check_gkm_vrs_coverage allows the same number of missing variations.
MAX_BAD_RECORDS=2

# NOTE: gkm_catvar, gkm_scv_condition, gkm_scv_statement, and the four rcv/vcv procs
# (gkm_rcv, gkm_rcv_statement, gkm_vcv, gkm_vcv_statement) are all called via their
# incremental wrappers (with gkm_scv_changed / gkm_rcvvcv_changed) directly in
# execute_bq_procedures. There is no longer a full-rebuild loop.
# NOTE: gkm_json_proc is RETIRED (Plan 4) — its 4 JSON-render tables (gkm_catvar,
# gkm_scv_statement, gkm_rcv_statement, gkm_vcv_statement) were never published and had no
# live consumer, so it is no longer called here. The gkm_dict_* tables are the published
# product; gkm_change_log, gkm_change_events and gkm_delta_build run directly after the rcv/vcv loop.

# --- END OF CONFIGURATION ---


# --- FUNCTIONS ---

generate_dataset_id() {
  local date=$1
  local date_underscored="${date//-/_}"
  local prefix="clinvar_${date_underscored}_"

  # Find the existing dataset matching this release date
  local match
  match=$(bq ls --project_id="$PROJECT_ID" --max_results=10000 \
    | awk '{$1=$1; print}' \
    | grep "^${prefix}" \
    | head -n 1)

  if [[ -n "$match" ]]; then
    echo "$match"
  else
    echo "ERROR: No dataset found matching '${prefix}*' in project ${PROJECT_ID}" >&2
    return 1
  fi
}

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

load_vrs_data() {
  local release_date=$1
  local dataset_id; dataset_id=$(generate_dataset_id "$release_date")
  local gcs_json_path="gs://${BUCKET_NAME}/${release_date}/dev/vi-final.jsonl.gz"

  echo "Attempting to load data for $release_date..."
  echo "  - BigQuery Table: $PROJECT_ID:$dataset_id.$TABLE_ID"
  echo "  - GCS Source: $gcs_json_path"

  if ! gcloud storage ls "$gcs_json_path" &>/dev/null; then
    echo "❌ ERROR: GCS file not found. Ensure Step 1 completed successfully: $gcs_json_path"; return 1;
  fi

  local staging="${dataset_id}.${TABLE_ID}_changed"

  # Always stage the loaded file first (it may be the changed subset or the whole
  # table, depending on how the extract ran). The mode is then DECIDED from the
  # data, not from a flag, so a full extract + incremental flag (or vice-versa)
  # cannot corrupt gkm_vrs.
  echo "  - Loading vi-final into staging ${staging}..."
  if ! bq --project_id="$PROJECT_ID" load --source_format=NEWLINE_DELIMITED_JSON --schema="$SCHEMA_FILE_PATH" --max_bad_records="$MAX_BAD_RECORDS" --ignore_unknown_values --replace "$staging" "$gcs_json_path"; then
    echo "❌ staging load failed."; return 1;
  fi

  # Resolve baseline + decide incremental vs full.
  local base_dataset base_has_vrs="false" staging_n changed_n="-1"
  base_dataset=$(bq --project_id="$PROJECT_ID" query --use_legacy_sql=false --format=csv --quiet \
    "SELECT schema_name FROM \`clinvar_ingest.schema_on\`((SELECT prev_release_date FROM \`clinvar_ingest.schema_on\`(DATE '${release_date}')))" \
    | tail -n 1 | tr -d '[:space:]')
  if [[ -n "$base_dataset" ]]; then
    base_has_vrs=$(bq --project_id="$PROJECT_ID" query --use_legacy_sql=false --format=csv --quiet \
      "SELECT COUNT(*)=1 FROM \`${base_dataset}.INFORMATION_SCHEMA.TABLES\` WHERE table_name='${TABLE_ID}'" \
      | tail -n 1 | tr -d '[:space:]')
  fi
  staging_n=$(bq --project_id="$PROJECT_ID" query --use_legacy_sql=false --format=csv --quiet \
    "SELECT COUNT(*) FROM \`${staging}\`" | tail -n 1 | tr -d '[:space:]')
  # changed-set count (only if the incremental extract produced the table)
  if [[ "$(bq --project_id="$PROJECT_ID" query --use_legacy_sql=false --format=csv --quiet \
      "SELECT COUNT(*)=1 FROM \`${dataset_id}.INFORMATION_SCHEMA.TABLES\` WHERE table_name='variation_vrs_changed'" | tail -n 1 | tr -d '[:space:]')" == "true" ]]; then
    changed_n=$(bq --project_id="$PROJECT_ID" query --use_legacy_sql=false --format=csv --quiet \
      "SELECT COUNT(*) FROM \`${dataset_id}.variation_vrs_changed\`" | tail -n 1 | tr -d '[:space:]')
  fi

  # Incremental only when: enabled, a baseline gkm_vrs exists, the changed-set
  # table exists, AND staging == changed-set count (i.e. vi-final really is the
  # changed subset). Otherwise a full replace from staging.
  if [[ "$INCREMENTAL" == "true" && -n "$base_dataset" && "$base_has_vrs" == "true" && "$changed_n" != "-1" && "$staging_n" == "$changed_n" ]]; then
    echo "  - Incremental: carry forward ${base_dataset}.${TABLE_ID} + merge ${staging_n} changed rows"
    check_gkm_vrs_coverage "$dataset_id" "The baseline ${base_dataset}.${TABLE_ID} merged with this release's changes" \
      "SELECT \`in\`.variation_id FROM \`${base_dataset}.${TABLE_ID}\`
         WHERE \`in\`.variation_id NOT IN (
           SELECT variation_id FROM \`${dataset_id}.variation_vrs_changed\`
           UNION DISTINCT SELECT variation_id FROM \`${dataset_id}.variation_vrs_removed\`)
       UNION ALL SELECT \`in\`.variation_id FROM \`${staging}\`" || return 1
    # Seed the new gkm_vrs from the baseline. Prefer a lightweight CLONE, but BigQuery caps
    # clone/snapshot chains at depth 3, and the incremental seed clones the prior release
    # every week, so the chain fills roughly every 3 releases. On that specific error, fall
    # back to a deep copy (CTAS): it reads the baseline regardless of its chain depth and
    # materializes a fresh depth-0 table, resetting the chain. Self-healing — no need to
    # touch prior published datasets. gkm_vrs is an unpartitioned/unclustered plain table,
    # so CTAS preserves it exactly.
    local seed_err
    if ! seed_err=$(bq --project_id="$PROJECT_ID" query --use_legacy_sql=false --quiet \
        "CREATE OR REPLACE TABLE \`${dataset_id}.${TABLE_ID}\` CLONE \`${base_dataset}.${TABLE_ID}\`" 2>&1); then
      # Normalize newlines: bq wraps its error to the terminal width, which can split
      # "chained clones or snapshots" across a line break and defeat a plain grep.
      if grep -qi "chained clones or snapshots" <<<"${seed_err//$'\n'/ }"; then
        echo "  - clone chain full; reseeding via deep copy (resets chain depth)"
        bq --project_id="$PROJECT_ID" query --use_legacy_sql=false --quiet \
          "CREATE OR REPLACE TABLE \`${dataset_id}.${TABLE_ID}\` AS SELECT * FROM \`${base_dataset}.${TABLE_ID}\`" \
          || { echo "❌ seed deep copy failed."; return 1; }
      else
        echo "❌ seed CLONE failed:" >&2; echo "$seed_err" >&2; return 1
      fi
    fi
    if bq --project_id="$PROJECT_ID" query --use_legacy_sql=false --quiet \
      "DELETE FROM \`${dataset_id}.${TABLE_ID}\`
         WHERE \`in\`.variation_id IN (
           SELECT variation_id FROM \`${dataset_id}.variation_vrs_changed\`
           UNION DISTINCT SELECT variation_id FROM \`${dataset_id}.variation_vrs_removed\`);
       INSERT INTO \`${dataset_id}.${TABLE_ID}\` SELECT * FROM \`${staging}\`;
       DROP TABLE \`${staging}\`;"; then
      echo "✅ BigQuery incremental gkm_vrs merge succeeded."; return 0;
    else
      echo "❌ BigQuery incremental merge failed."; return 1;
    fi
  fi

  # Full replace: gkm_vrs = staging (staging is the whole table, or no usable
  # baseline / mismatch was detected).
  echo "  - Full replace (INCREMENTAL=${INCREMENTAL}, baseline gkm_vrs=${base_has_vrs}, staging=${staging_n}, changed=${changed_n})"
  check_gkm_vrs_coverage "$dataset_id" "The staged translation ${staging}" \
    "SELECT \`in\`.variation_id FROM \`${staging}\`" || return 1
  if bq --project_id="$PROJECT_ID" query --use_legacy_sql=false --quiet \
    "CREATE OR REPLACE TABLE \`${dataset_id}.${TABLE_ID}\` CLONE \`${staging}\`; DROP TABLE \`${staging}\`;"; then
    echo "✅ BigQuery full gkm_vrs load succeeded."; return 0;
  else
    echo "❌ BigQuery full load failed."; return 1;
  fi
}

execute_bq_procedures() {
  local release_date=$1
  echo "Executing BigQuery stored procedures for date: $release_date"

  # catvar + scv are incremental (Plans 1-2); their build procs self-guard + fall back to
  # full. GKS_FULL forces the full wrappers for this run only (e.g. run-release.sh --full-procs).
  if [[ "$GKS_FULL" == "true" ]]; then
    echo "  - Calling procedure: clinvar_ingest.gkm_catvar_proc (FULL, GKS_FULL=true)..."
    if ! bq --project_id="$PROJECT_ID" query --quiet --use_legacy_sql=false \
        "CALL \`clinvar_ingest.gkm_catvar_proc\`('$release_date', FALSE)" > /dev/null; then
      echo "❌ gkm_catvar_proc (full) FAILED"; return 1;
    fi
  else
    echo "  - Calling procedure: clinvar_ingest.gkm_catvar_proc_incremental..."
    if ! bq --project_id="$PROJECT_ID" query --quiet --use_legacy_sql=false \
        "CALL \`clinvar_ingest.gkm_catvar_proc_incremental\`('$release_date', FALSE)" > /dev/null; then
      echo "❌ gkm_catvar_proc_incremental FAILED"; return 1;
    fi
  fi
  echo "    ✅ Success."

  # scv (Plan 2): compute the shared changed-set/audit FIRST, then the two incremental
  # scv procs (condition before statement — statement joins {S}.gkm_scv_condition_sets).
  echo "  - Calling procedure: clinvar_ingest.gkm_scv_changed..."
  if ! bq --project_id="$PROJECT_ID" query --quiet --use_legacy_sql=false \
      "CALL \`clinvar_ingest.gkm_scv_changed\`('$release_date')" > /dev/null; then
    echo "❌ gkm_scv_changed FAILED"; return 1;
  fi
  echo "    ✅ Success."
  for scv_proc in gkm_scv_condition gkm_scv_statement; do
    if [[ "$GKS_FULL" == "true" ]]; then
      echo "  - Calling procedure: clinvar_ingest.${scv_proc}_proc (FULL, GKS_FULL=true)..."
      if ! bq --project_id="$PROJECT_ID" query --quiet --use_legacy_sql=false \
          "CALL \`clinvar_ingest.${scv_proc}_proc\`('$release_date', FALSE)" > /dev/null; then
        echo "❌ ${scv_proc}_proc (full) FAILED"; return 1;
      fi
    else
      echo "  - Calling procedure: clinvar_ingest.${scv_proc}_proc_incremental..."
      if ! bq --project_id="$PROJECT_ID" query --quiet --use_legacy_sql=false \
          "CALL \`clinvar_ingest.${scv_proc}_proc_incremental\`('$release_date', FALSE)" > /dev/null; then
        echo "❌ ${scv_proc}_proc_incremental FAILED"; return 1;
      fi
    fi
    echo "    ✅ Success."
  done

  # rcv/vcv (Plan 3): compute the shared impacted-parent sets FIRST, then the four
  # incremental rcv/vcv procs (rcv before rcv_statement, vcv before vcv_statement —
  # the statements read the agg tables). RCV and VCV are independent aggregates.
  echo "  - Calling procedure: clinvar_ingest.gkm_rcvvcv_changed..."
  if ! bq --project_id="$PROJECT_ID" query --quiet --use_legacy_sql=false \
      "CALL \`clinvar_ingest.gkm_rcvvcv_changed\`('$release_date')" > /dev/null; then
    echo "❌ gkm_rcvvcv_changed FAILED"; return 1;
  fi
  echo "    ✅ Success."
  for rv_proc in gkm_rcv gkm_rcv_statement gkm_vcv gkm_vcv_statement; do
    if [[ "$GKS_FULL" == "true" ]]; then
      echo "  - Calling procedure: clinvar_ingest.${rv_proc}_proc (FULL, GKS_FULL=true)..."
      if ! bq --project_id="$PROJECT_ID" query --quiet --use_legacy_sql=false \
          "CALL \`clinvar_ingest.${rv_proc}_proc\`('$release_date', FALSE)" > /dev/null; then
        echo "❌ ${rv_proc}_proc (full) FAILED"; return 1;
      fi
    else
      echo "  - Calling procedure: clinvar_ingest.${rv_proc}_proc_incremental..."
      if ! bq --project_id="$PROJECT_ID" query --quiet --use_legacy_sql=false \
          "CALL \`clinvar_ingest.${rv_proc}_proc_incremental\`('$release_date', FALSE)" > /dev/null; then
        echo "❌ ${rv_proc}_proc_incremental FAILED"; return 1;
      fi
    fi
    echo "    ✅ Success."
  done

  echo "  - Calling procedure: clinvar_ingest.gkm_change_log..."
  bq --project_id="$PROJECT_ID" query --quiet --use_legacy_sql=false \
    "CALL \`clinvar_ingest.gkm_change_log\`('$release_date')" > /dev/null \
    || { echo "❌ gkm_change_log FAILED"; return 1; }
  # Change events (1.3.0): read this release's change log; gkm_delta_build copies this release's events.
  echo "  - Calling procedure: clinvar_ingest.gkm_change_events..."
  bq --project_id="$PROJECT_ID" query --quiet --use_legacy_sql=false \
    "CALL \`clinvar_ingest.gkm_change_events\`('$release_date')" > /dev/null \
    || { echo "❌ gkm_change_events FAILED"; return 1; }
  echo "  - Calling procedure: clinvar_ingest.gkm_delta_build..."
  bq --project_id="$PROJECT_ID" query --quiet --use_legacy_sql=false \
    "CALL \`clinvar_ingest.gkm_delta_build\`('$release_date')" > /dev/null \
    || { echo "❌ gkm_delta_build FAILED"; return 1; }

  echo "✅ All BigQuery procedures completed successfully."; return 0;
}


# --- MAIN EXECUTION ---

# Arguments: <release_date> [start_step]
date="${1:-}"
START_STEP="${2:-1}"

if [[ -z "$date" ]]; then
  echo "❌ Usage: $0 <YYYY-MM-DD> [start_step]"; exit 1
fi
if ! [[ "$date" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]]; then
  echo "❌ Error: Invalid release date '$date'. Expected format YYYY-MM-DD."; exit 1
fi
if ! [[ "$START_STEP" =~ ^[1-3]$ ]]; then
  echo "❌ Error: Invalid start step '$START_STEP'. Please provide a number between 1 and 3."; exit 1
fi

echo "Starting ClinVar 3-Step Pipeline for ${date}..."
echo "Project: $PROJECT_ID"
echo ">>> Starting from Step ${START_STEP} <<<"
echo "=================================================="

# --- STEP 1: Execute Cloud Run Job ---
if (( START_STEP <= 1 )); then
  echo "[1/3] Executing Cloud Run job..."
  # The upstream cloud vrsify's output (clinvar-ingest's clinvar-ingest-vrsify job); run-release.sh step 1 checks
  # that it is the translation of this release's current vi.jsonl.gz.
  INPUT_FILE="gs://${BUCKET_NAME}/${date}/dev/vi-vrs-python.jsonl.gz"
  OUTPUT_FILE="gs://${BUCKET_NAME}/${date}/dev/vi-final.jsonl.gz"
  if ! gcloud run jobs execute "$GCLOUD_JOB_NAME" --project "$PROJECT_ID" --args "$INPUT_FILE" --args "$OUTPUT_FILE" --wait --region "$GCLOUD_JOB_REGION"; then
    echo "❌ [FAIL] Cloud Run job failed for ${date}."; exit 1
  fi
  echo "✅ Cloud Run job completed."
fi

# --- STEP 2: Load Data into BigQuery ---
if (( START_STEP <= 2 )); then
  echo "[2/3] Loading data into BigQuery..."
  if ! load_vrs_data "$date"; then
    echo "❌ [FAIL] BigQuery data load failed for ${date}."; exit 1
  fi
  echo "✅ BigQuery data load completed."
fi

# --- STEP 3: Execute BigQuery Stored Procedures ---
if (( START_STEP <= 3 )); then
  echo "[3/3] Executing downstream BigQuery procedures..."
  if ! execute_bq_procedures "$date"; then
    echo "❌ [FAIL] BigQuery procedure execution failed for ${date}."; exit 1
  fi
  echo "✅ BigQuery procedures completed."
fi

echo; echo "=================================================="
echo "✅ All steps completed successfully for ${date}."
exit 0
