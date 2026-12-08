# Architecture Decision Records (ADRs)

One short, dated file per significant decision — why we chose an approach, not just what the code does. ADRs
are the shared, PR-reviewed record of the project's moving picture; `CLAUDE.md` points here rather than
importing them so they don't bloat every session's context.

## Conventions

- Filename: `NNNN-kebab-title.md` (zero-padded, monotonically increasing).
- Copy [`0000-template.md`](0000-template.md) to start.
- Keep it short. Link to the fuller design spec in `superpowers/specs/` when there is one.
- Status: `Proposed` → `Accepted` → (later) `Superseded by NNNN`. Don't rewrite history — supersede.
- Land ADRs via PR review, like code.

## Index

- [0001 — Incremental pipeline with carry-forward + delta publishing](0001-incremental-pipeline-and-deltas.md)
- [0002 — Monthly full bundle anchored to ClinVar's monthly index](0002-monthly-full-anchored-to-clinvar-index.md)
- [0003 — Roadmap generated from label-authorized discussions](0003-roadmap-from-labeled-discussions.md)
- [0004 — Schema versioning & release change-management](0004-schema-versioning-and-release-management.md)
- [0005 — R2 distribution domain, CDN caching, and fee protection](0005-r2-custom-domain-and-cdn.md)
- [0006 — Ship the proposition reorganization as 1.1.0, in place under `/v1/`](0006-ship-1.1.0-in-place-under-v1.md)
- [0007 — Pipeline principles and simplification](0007-pipeline-principles-and-simplification.md)
- [0008 — Bundles are the public record: immutability, archives, version lines and download metrics](0008-bundles-are-the-public-record.md)
- [0009 — R2 layout mirrors NCBI ClinVar](0009-r2-layout-mirrors-ncbi-clinvar.md)
- [0010 — Automated monthly release announcements](0010-automated-monthly-release-announcements.md)
- [0011 — Versioned documentation](0011-versioned-documentation.md)
- [0012 — Documentation examples must run, and say what they need](0012-runnable-doc-examples.md)
- [0013 — Serve the documentation at clinvar-gkm.org](0013-docs-on-clinvar-gkm-org.md)
- [0014 — Retention of BigQuery release tables](0014-bigquery-release-dataset-retention.md)
- [0015 — ClinVar-GKM SCV statement profiles modelled on the VA-Spec community profiles](0015-clinvar-gkm-scv-statement-profiles.md)
- [0016 — clinvar-ingest rebuilds variation identity in full](0016-variation-identity-full-rebuild.md)
- [0017 — A failed table diff is reported and never leaves a stale table](0017-diff-failures-visible-never-stale.md)
