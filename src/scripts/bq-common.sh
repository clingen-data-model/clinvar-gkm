#!/bin/bash
# Shared BigQuery helpers. Source it; it sets no options and runs nothing.

# release_dataset_id <project_id> <YYYY-MM-DD>
# Print the release dataset (e.g. clinvar_2026_11_29_v2_7_1) for exactly that release date, as
# clinvar_ingest.schema_on resolves it: when two datasets share the date, the one with the highest
# pipeline version. clinvar-ingest's stored procedures write to that dataset and its job refuses to
# run when schema_on disagrees with the dataset it processes, so every script resolves it the same
# way (not the first `bq ls` match, which sorts v2_7_0 before v2_7_1). Fails when the query fails or
# no dataset has that release date.
release_dataset_id() {
  local project_id=$1 date=$2 out
  if ! out=$(bq --project_id="$project_id" query --use_legacy_sql=false --format=csv --quiet \
      "SELECT schema_name FROM \`clinvar_ingest.schema_on\`(DATE '${date}') WHERE release_date = DATE '${date}'"); then
    echo "ERROR: could not resolve the dataset for ${date} with clinvar_ingest.schema_on in ${project_id}" >&2
    return 1
  fi
  # --format=csv prints a header line, and nothing at all when there are no rows
  out=$(tail -n +2 <<<"$out" | tr -d '[:space:]')
  if [[ -z "$out" ]]; then
    echo "ERROR: no dataset for release date ${date} in ${project_id} (clinvar_ingest.schema_on)" >&2
    return 1
  fi
  echo "$out"
}
