# VCV Statement Extensions

## Overview

!!! tip "Schema Reference"
    For the canonical extension reference tables (extension names, value types, and descriptions), see [VCV Statements — Extensions](../../output-reference/vcv-statements.md#extensions).

VCV aggregate statement records contain `extensions` arrays at two structural levels — on the top-level `Statement` and on the `classification` object. Extensions carry aggregate review status information and classification context that are not part of the GA4GH VA-Spec statement model but are essential for interpreting the aggregation outcome.

All extensions follow the structure `{ "name": "<extension_name>", "value": <value> }`.

---

## Statement Extensions

Extensions on the top-level VCV `Statement` record.

<div class="field-table" markdown>

| Extension | Type | Description |
|---|---|---|
| `clinvarReviewStatus` | string | The aggregate review status derived from the submission level and aggregation outcome. See [Aggregate Review Status](vcv-aggregation-rules.md#aggregate-review-status) for the complete value table. Absent on the somatic priority-layer statements. |
| `clinvarVcvId` | string | From 1.3.0. The VCV accession without its version, `variation_archive.id` (e.g., `VCV000012582`). On every layer's statement. |
| `clinvarVcvVersion` | string | From 1.3.0. The VCV version, `variation_archive.version`, as a string (e.g., `63`), the number in the statement id. Always present. |

</div>

### Example

```json
[
  { "name": "clinvarReviewStatus", "value": "criteria provided, multiple submitters, no conflicts" },
  { "name": "clinvarVcvId", "value": "VCV000012582" },
  { "name": "clinvarVcvVersion", "value": "63" }
]
```

Review status values:

- `practice guideline` — PG
- `reviewed by expert panel` — EP
- `criteria provided, single submitter` — CP with one submitter
- `criteria provided, multiple submitters, no conflicts` — CP concordant
- `criteria provided, conflicting classifications` — CP conflicting
- `no assertion criteria provided` — NOCP
- `no classification provided` — NOCL
- `flagged submission` — FLAG

---

## Classification Extensions

Extensions on the `classification` MappableConcept within the Statement.

<div class="field-table" markdown>

| Extension | Type | Description |
|---|---|---|
| `conflictingExplanation` | string | A formatted breakdown of conflicting classification counts. Present only when the classification is conflicting. |

</div>

### Example

A conflicting CP classification:

```json
{
  "conceptType": "Classification",
  "name": "Conflicting classifications of pathogenicity",
  "extensions": [
    { "name": "conflictingExplanation", "value": "Pathogenic(3); Likely pathogenic(2)" }
  ]
}
```

!!! note
    The `conflictingExplanation` extension is only present when multiple distinct significance values exist for a conflict-detectable proposition type. Non-conflicting classifications and single-submitter aggregations do not include this extension.

A non-conflicting classification has no extensions on the classification object:

```json
{
  "conceptType": "Classification",
  "name": "Pathogenic"
}
```

---

## Contributions

From 1.3.0, `gkm_vcv_statement_proc` also writes each VCV statement's `contributions`, beside its extensions, in
every layer's temporary table and in the incremental carry-forward. Each is a `Contribution` with an
`activityType` and a `date` and no `contributor`:

| `activityType` | Source |
| --- | --- |
| `created` | `variation_archive.date_created` |
| `evaluated` | `variation_archive_classification.date_last_evaluated` for the layer's statement type: `GermlineClassification` (G), `SomaticClinicalImpact` (S-SCI) or `OncogenicityClassification` (S-ONCO) |

A missing date gives no contribution of that type, and no dates give no `contributions` field.
`variation_archive.date_last_updated` is not used: ClinVar moves it without a new version, so it would put about
100,000 unchanged VCVs in every weekly delta. See
[VCV Statements — Contributions](../../output-reference/vcv-statements.md#contributions).
