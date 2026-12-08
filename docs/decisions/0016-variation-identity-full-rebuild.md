# 0016 — clinvar-ingest rebuilds variation identity in full

- **Status:** Accepted
- **Date:** 2026-12-08
- **Issue:** [clinvar-ingest #317](https://github.com/clingen-data-model/clinvar-ingest/issues/317), items 1 and 6
- **Amends:** [ADR 0001](0001-incremental-pipeline-and-deltas.md) for the variation identity stage

## Context

[ADR 0001](0001-incremental-pipeline-and-deltas.md) made variation identity incremental: re-parse only the variations
that changed since the prior release, copy the rest forward, and rebuild in full when the `gkm_pipeline_version` stamp
changes. The stamp never covered variation identity. Since clinvar-ingest pipeline v2.7.0, clinvar-ingest's stored
procedures job calls `variation_identity_incremental` for every release:

- Its guard checks only that the baseline's four output tables and the current release's three `diff_*` tables
  *exist*. Nothing records which version of the transform built the baseline.
- `gkm_pipeline_version` is written later, by this project's `run-release.sh` step 2. Its `gate_key` is a hash of
  this repository's git history, which the clinvar-ingest job has no copy of.
- The transform is not only this repository's code. The UDFs it calls (`parseHGVS`, `parseSequenceLocations`,
  `parseXRefs`, `parseAttributeSet`, `deriveHGVS`) are maintained in clinvar-ingest-bq-tools.

So after a transform change, the carried-forward rows keep the old output. The change also hides itself:
`variation_vrs_changed` finds the variations to translate by comparing the new `variation_identity` with the prior
release's. Carried-forward rows match exactly, so they are never exported and never translated again. For the same
reason, the export can only hold variations the `diff_*` tables flagged. A diff that misses a change (and
`dataset_diff_required` reports success even when a table's diff fails) silently shortens the export.

**It happened once.** Commit `e0fe8e9b` (2026-10-18) gave every aggregate in the procedure a total order. It was
deployed on 2026-10-21, and the next six releases (2026-10-24 to 2026-11-29) were built incrementally. On
2026-12-08 we rebuilt the 2026-11-29 release in full into a scratch dataset and compared it with the incremental
build:

| Table | Rows | Differ |
| --- | --- | --- |
| `variation_identity` | 4,714,192 | 0 |
| `variation_loc` | 9,362,927 | 0 |
| `variation_xref` | 5,908,433 | 0 |
| `variation_hgvs` | 43,678,031 | 6,033 rows (5,930 variations), `expr` array order only |

No value changed, and no extra variations needed translating. But for six weeks incremental output did not equal a
full rebuild (principle 4 of [ADR 0007](0007-pipeline-principles-and-simplification.md)), and nothing reported it.

**Cost.** ADR 0007 asks for cost data before deciding where carry-forward pays for itself. From BigQuery job
history, standalone runs in `clingen-dev`:

| Build | Wall time | Slot-hours | Billed |
| --- | --- | --- | --- |
| Full | ~3 min | ~6.5 | ~0.11 TiB |
| Incremental | ~2 min | ~1 | ~0.05 TiB |

The stored procedures job that runs it takes about 30 minutes and 6.5 TiB per release.

## Decision

clinvar-ingest's stored procedures job calls the full `variation_identity(on_date, FALSE)` for every release, not
`variation_identity_incremental`.

- `dataset_diff_on` still runs first. The downstream `gkm_*` procedures read its `diff_*` tables.
- The `vi.jsonl.gz` export stays a delta. `variation_vrs_changed` still compares the new `variation_identity` with
  the prior release's, and only changed rows are translated.
- `variation_identity_incremental` and its guard stay deployed and documented, but no pipeline step calls them.

Alternatives considered:

- **A version stamp for the guard.** Hash the deployed definitions of `variation_identity_build` and its UDFs
  (`INFORMATION_SCHEMA.ROUTINES`) and rebuild in full when the baseline's hash differs. This fixes the drift but
  keeps the carry-forward and a hand-kept list of dependencies to save about 0.06 TiB a release. It does nothing for
  a diff that misses a change.
- **A forced full rebuild once a month.** Limits drift to about four weeks, but keeps both problems in between.

## Consequences

- A change to the procedure or its UDFs takes effect on the next release with no manual step. Every variation whose
  row it changes is exported and translated again.
- Which variations are translated no longer depends on the `diff_*` tables being right
  ([clinvar-ingest #317](https://github.com/clingen-data-model/clinvar-ingest/issues/317) item 6). A failed or wrong
  diff can still affect the downstream `gkm_*` procedures; see [ADR 0017](0017-diff-failures-visible-never-stale.md).
- Each release costs about one more minute, 5.5 slot-hours and 0.06 TiB.
- The first full build reorders the 6,033 `variation_hgvs` rows above. `variation_identity` does not change, so no
  extra variations are translated.
- The next release reads only the baseline's `variation_identity`, not its `variation_loc`, `_hgvs` or `_xref`
  ([ADR 0014](0014-bigquery-release-dataset-retention.md)).
- Whether to remove `variation_identity_incremental` is left to ADR 0007's review of the incremental machinery.
- [#328](https://github.com/clingen-data-model/clinvar-gkm/issues/328) plans to translate every expression of every
  variation (about 15× today's volume) and publish the results as categorical variant members. This decision holds
  under that plan: every expression already lands in `variation_hgvs` and `variation_loc`, which the full parse builds
  anyway, and the translation volume is controlled by keying it by expression, not by how these tables are built.
  Revisit this ADR if collecting those expressions needs more than those two tables.
