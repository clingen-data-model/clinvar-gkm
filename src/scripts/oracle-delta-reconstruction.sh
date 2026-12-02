#!/bin/bash
# oracle-delta-reconstruction.sh — prove the published delta reconstructs the full set.
# For each tracked dict: recon = (baseline WHERE pk NOT IN deletes AND pk NOT IN delta-keys)
#                                UNION ALL delta_<T>;  compare recon vs compare-release full.
# A table with a row filter (row_filter below) is filtered on every side first.
# Requires gkm_change_log + gkm_delta_build to have run for COMPARE.
# Usage: ./oracle-delta-reconstruction.sh <baseline_date> <compare_date> <version> [<compare_version>]
#   <compare_version> defaults to <version>; pass it when the two datasets carry different suffixes
#   (e.g. 2026-10-31 v2_6_1 -> 2026-11-08 v2_7_0).
set -euo pipefail
BASE="${1:?baseline date}"; COMP="${2:?compare date}"; VER="${3:?version}"; CVER="${4:-${VER}}"
PROJECT="${CLOUDSDK_CORE_PROJECT:-clingen-dev}"
BDS="clinvar_${BASE//-/_}_${VER}"
CDS="clinvar_${COMP//-/_}_${CVER}"
RECON="clinvar_${COMP//-/_}_${CVER}_recon"
# The compare release's rows that pass a table's row filter (only for tables that have one).
CMP="${RECON}_cmp"

# Drop the scratch datasets on ANY exit (including a mid-loop bq failure), not just the
# happy path — otherwise set -e would abort before cleanup and leak them.
trap 'bq --project_id="$PROJECT" rm -r -f -d "$RECON" >/dev/null 2>&1 || true; bq --project_id="$PROJECT" rm -r -f -d "$CMP" >/dev/null 2>&1 || true' EXIT

bq --project_id="$PROJECT" mk -f --dataset "$RECON" >/dev/null 2>&1 || true

# A table's row filter: the same predicate gkm_change_log's `tracked` list and export-gkm-dicts.sh
# apply (1.3.0, P2), so the oracle reconstructs exactly what a bundle publishes. Keep them the same.
row_filter() {
  case "$1" in
    gkm_dict_condition_set) echo "ARRAY_LENGTH(concepts) > 1" ;;
    *) echo "TRUE" ;;
  esac
}

# base dict table + pk expr (as "table pk" pairs — indexed array works on bash 3.2/macOS;
# associative arrays do not). Merged sections listed per underlying table.
# gkm_scv_condition_sets is tracked+delta'd but NOT a published bundle section -> excluded.
PAIRS=(
  "gkm_dict_sequence_reference key" "gkm_dict_location key" "gkm_dict_allele key"
  "gkm_dict_copy_number_count key" "gkm_dict_copy_number_change key" "gkm_dict_gene key"
  "gkm_dict_submitter key" "gkm_dict_proposition key" "gkm_dict_vcv_proposition key"
  "gkm_dict_rcv_proposition key"
  "gkm_dict_variation id" "gkm_dict_condition id" "gkm_dict_condition_set id"
  "gkm_dict_therapy key" "gkm_dict_therapygroup key"
  "gkm_dict_evidence_line id" "gkm_dict_vcv_evidence_line id" "gkm_dict_rcv_evidence_line id"
  "gkm_dict_scv id" "gkm_dict_vcv id" "gkm_dict_rcv id"
)

FAIL=0
for pair in "${PAIRS[@]}"; do
  T="${pair%% *}"; K="${pair##* }"; F="$(row_filter "${T}")"
  # reconstruct into RECON.<T>: carry forward baseline rows that are neither deleted nor in
  # the delta (the delta supplies A and the NEW content of U), then UNION the delta payload.
  # Every side passes the row filter, as the published baseline and delta do.
  bq --project_id="$PROJECT" query --quiet --use_legacy_sql=false "
    CREATE OR REPLACE TABLE \`${RECON}.${T}\` AS
    SELECT * FROM \`${BDS}.${T}\` b
    WHERE (${F})
      AND CAST(b.${K} AS STRING) NOT IN (
            SELECT pk FROM \`${CDS}.gkm_change_log\` WHERE table_name='${T}' AND change_type='D')
      AND CAST(b.${K} AS STRING) NOT IN (
            SELECT CAST(${K} AS STRING) FROM \`${CDS}.delta_${T}\` WHERE (${F}))
    UNION ALL
    SELECT * FROM \`${CDS}.delta_${T}\` WHERE (${F})
  " >/dev/null
  # ...and is compared with the compare release's rows that pass it.
  FULL_DS="${CDS}"
  if [[ "${F}" != "TRUE" ]]; then
    FULL_DS="${CMP}"
    bq --project_id="$PROJECT" mk -f --dataset "$CMP" >/dev/null 2>&1 || true
    bq --project_id="$PROJECT" query --quiet --use_legacy_sql=false "
      CREATE OR REPLACE TABLE \`${CMP}.${T}\` AS SELECT * FROM \`${CDS}.${T}\` WHERE (${F})
    " >/dev/null
  fi
  # compare recon vs compare full via the 3-arg canonical multiset oracle (PROCEDURE -> CALL).
  # --format=csv last line = data row: table_name,a_only,b_only,canonical_diffs.
  OUT=$(bq --project_id="$PROJECT" query --quiet --use_legacy_sql=false --format=csv \
    "CALL \`clinvar_ingest.gkm_oracle_compare\`('${RECON}','${FULL_DS}','${T}')" | tail -1)
  echo "  ${OUT}"
  echo "${OUT}" | awk -F, '{ if ($2+$3+$4 != 0) exit 1 }' || { echo "  MISMATCH on ${T}"; FAIL=1; }
done

if (( FAIL )); then echo "FAILED delta reconstruction oracle"; exit 1; fi
echo "PASSED delta reconstruction oracle: all sections 0,0,0"
