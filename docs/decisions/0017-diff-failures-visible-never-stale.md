# 0017 — A failed table diff is reported and never leaves a stale table

- **Status:** Accepted
- **Date:** 2026-12-08
- **Issue:** [clinvar-ingest #317](https://github.com/clingen-data-model/clinvar-ingest/issues/317), item 4

## Context

clinvar-ingest's stored procedures job runs `dataset_diff_on` for every release. It calls `dataset_diff_required`,
which diffs 14 ClinVar tables against the prior release into `<release>.diff_<table>`. Each table's diff is wrapped
in `EXCEPTION WHEN ERROR`, which emits a `SKIPPED <table>: <message>` row and carries on. The procedure reports
success whatever fails, and the `SKIPPED` rows are script output nobody reads.

The procedures that read these tables each check that their tables *exist*, and build in full when one is missing
(table lists from the source on `main`; the deployed procedures have the same checks, 2026-12-08):

| Procedure | `diff_*` tables it requires | When one is missing |
| --- | --- | --- |
| `gkm_scv_changed` | `clinical_assertion`, `trait`, `trait_set`, `trait_mapping`, `clinical_assertion_trait`, `clinical_assertion_trait_set`, `rcv_mapping`, `submitter` | every SCV counts as changed, and every SCV gone since the baseline as removed |
| `gkm_rcvvcv_changed` | `rcv_mapping`, `rcv_accession`, `variation_archive` | every RCV and VCV counts as impacted |
| `gkm_catvar_build` | `variation`, `clinical_assertion`, `clinical_assertion_variation`, `gene_association` | full build |

`variation_identity` no longer reads them ([ADR 0016](0016-variation-identity-full-rebuild.md)). No procedure checks
for `diff_gene`.

`gkm_scv_condition` and `gkm_scv_statement` check only `diff_clinical_assertion`, `diff_trait` and `diff_trait_set`,
plus the two sets `gkm_scv_changed` writes. So when another of its tables is missing they still run incrementally,
recomputing every SCV and dropping the removed ones. Until this decision, `gkm_scv_changed` marked nothing as removed in
that case, so SCVs deleted that week were carried forward from the baseline; it now marks them.

So a missing diff table is safe. Two gaps remain:

1. **A stale table passes the check.** When a release is processed again and a table's diff fails, that table's
   `CREATE OR REPLACE` never runs. The table from the earlier run stays in place and looks valid.
2. **Nobody is told.** A failure turns that week's downstream build into a full build, or with a stale table a wrong
   incremental one, and every step reports success.

The predictable failure is gone: `variation_archive_classification`, which has no `release_date` column, was removed
from the list in #118. Failures now come from a ClinVar schema change, a missing table or a transient BigQuery
error, and a schema change is where a quiet failure does the most harm.

Raising an error was considered. It fails the stored procedures job, and the job then processes no later release
until someone deletes the release's `processing_history` row. The last such pause (a validation error on 2026-09-24)
lasted about six days.

## Decision

- `dataset_diff_required` drops the release's existing `diff_<table>` before diffing that table. A failed diff then
  leaves the table missing, never stale, and the consumers above build in full.
- After the stored procedures run, clinvar-ingest checks that all 14 `diff_*` tables exist and were created during
  that run. If any was not, it posts a Slack alert naming the tables. The job does not fail and does not pause.

## Consequences

- A failed diff costs one full downstream build that week, and someone hears about it the same day.
- A rerun of a release can no longer pick up a diff from an earlier run.
- This only holds while every procedure that reads a `diff_*` table builds in full when that table is missing. Any
  new consumer must do the same.
