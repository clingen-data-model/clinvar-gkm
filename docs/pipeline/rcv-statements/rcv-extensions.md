# RCV Statement Extensions

## Overview

!!! tip "Schema Reference"
    For the canonical extension reference tables (extension names, value types, and descriptions), see [RCV Statements — Extensions](../../output-reference/rcv-statements.md#extensions).

RCV aggregate statement records contain `extensions` arrays at two structural levels — on the top-level `Statement` and on the `classification` object. Extensions carry aggregate review status information and classification context that are not part of the GA4GH VA-Spec statement model but are essential for interpreting the aggregation outcome.

RCV extensions follow the same patterns as [VCV extensions](../vcv-statements/vcv-extensions.md). The key structural difference is that RCV statements are scoped to a specific condition — the condition reference is on the proposition (via `#/condition/` or `#/conditionSet/`), not embedded in the extensions.

All extensions follow the structure `{ "name": "<extension_name>", "value": <value> }`.

---

## Statement Extensions

Extensions on the top-level RCV `Statement` record.

<div class="field-table" markdown>

| Extension | Type | Description |
|---|---|---|
| `clinvarReviewStatus` | string | The aggregate review status derived from the submission level and aggregation outcome. Same value set as VCV. Absent on the somatic priority-layer statements. |
| `clinvarRcvId` | string | From 1.3.0. The RCV accession without its version, `rcv_accession.id` (e.g., `RCV001781420`). On every layer's statement. |
| `clinvarRcvVersion` | string | From 1.3.0. The RCV version, `rcv_accession.version`, as a string (e.g., `1`), the number in the statement id. Always present. |

</div>

### Example

```json
[
  { "name": "clinvarReviewStatus", "value": "criteria provided, conflicting classifications" },
  { "name": "clinvarRcvId", "value": "RCV001781420" },
  { "name": "clinvarRcvVersion", "value": "1" }
]
```

See [VCV Statement Extensions](../vcv-statements/vcv-extensions.md#statement-extensions) for the full list of review status values.

---

## Classification Extensions

Extensions on the `classification` MappableConcept within the Statement.

<div class="field-table" markdown>

| Extension | Type | Description |
|---|---|---|
| `conflictingExplanation` | string | A formatted breakdown of conflicting classification counts. Present only when the classification is conflicting. |

</div>

### Example

A conflicting RCV classification:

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
    The `conflictingExplanation` extension follows the same rules as VCV — present only when multiple distinct significance values exist for a conflict-detectable proposition type.

---

## SCI Classification Label Format

For somatic clinical impact (SCI) propositions, the RCV aggregate classification label includes the tier, assertion type, and clinical significance:

```text
<tier_label> - <assertion_type> - <clinical_significance> (<scv_count>)
```

Examples:

- `Tier I - Strong - diagnostic - supports diagnosis (1)`
- `Tier I - Strong - therapeutic - sensitivity/response (2)`
- `Tier II - Potential - prognostic - poor outcome (1)`

The condition/tumor name is not included in the classification label because it is already represented in the proposition's `object` reference.

---

## Contributions

From 1.3.0, `gkm_rcv_statement_proc` also writes each RCV statement's `contributions`, in every layer's temporary
table and in the incremental carry-forward: one `evaluated` contribution, from
`rcv_accession_classification.date_last_evaluated` for the layer's statement type, with no `contributor`. ClinVar
gives an RCV no created or updated date. An RCV with no evaluated date has no `contributions` field. See
[RCV Statements — Contributions](../../output-reference/rcv-statements.md#contributions).
