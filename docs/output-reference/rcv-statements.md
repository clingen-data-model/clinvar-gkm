# RCV Statements

!!! abstract "What this page answers"
    What ClinVar's aggregate says about one variant for one condition. Read it when you need a condition-specific
    classification (for example, a variant's pathogenicity for cystic fibrosis rather than across all its
    conditions). It builds on [VCV Statements](vcv-statements.md#layer-hierarchy), which explains the layers.

## Overview

The `rcv` bundle section contains one record per condition-level aggregate classification. Each record is a `Statement` that aggregates individual [SCV](../reference/glossary.md#scv) submissions for the same variant **and condition** into a hierarchical summary — combining classifications across submission levels to produce a single condition-specific result. [RCV](../reference/glossary.md#rcv) is ClinVar's variant-and-condition record.

RCV statements differ from VCV statements in one important way: **condition-scoped aggregation** — each RCV is scoped to a specific condition (identified by `trait_set_id`), whereas [VCV](../reference/glossary.md#vcv) statements aggregate across all conditions for a variant. The condition is a `#/condition/` record or a [`conditionSet`](../reference/glossary.md#conditionset).

From 1.3.0, every RCV statement also carries its RCV accession and version in extensions and the RCV's last-evaluated date in `contributions`.

RCV statements use `#/` references for [propositions](../reference/glossary.md#proposition), contributing SCVs, and lower-level RCV groupings. They are produced by the [RCV Procedures](../pipeline/rcv-statements/rcv-proc.md).

---

## Record Structure

Each record is a `Statement` with the following top-level fields:

<div class="field-table" markdown>

| Field | Type | Description |
| --- | --- | --- |
| `id` | string | RCV layer ID — e.g., `RCV001781420.1-G-PATH-CP` |
| `type` | string | Always `Statement` |
| `proposition` | string | `#/proposition<Meaning>/{id}` reference to the aggregate proposition (the section is set by the proposition `type`; see [ID References](id-references.md)) |
| `classification` | object | MappableConcept — the aggregate classification label and its `primaryCoding`. See [Classification](#classification) |
| `strength` | object | MappableConcept — the aggregate evidence strength |
| `direction` | string | `supports`, `disputes`, or `neutral` — the direction the SCVs carry for the aggregate classification. See [VCV Direction](vcv-statements.md#direction) |
| `quality` | object | Concept struct with `conceptType: "Quality"` and `name` (the submission level label, e.g., `criteria provided`, `expert panel`) |
| `extensions` | array of [Extension](#extensions) | ClinVar-specific aggregate metadata: the review status and, from 1.3.0, the RCV accession and version. See [Extensions](#extensions) |
| `contributions` | array | From 1.3.0: the RCV's last-evaluated date. See [Contributions](#contributions) |
| `hasEvidenceLines` | array | `#/evidenceLine/` references to contributing and non-contributing evidence. See [Evidence Lines](#evidence-lines) |

</div>

The `classification`, `strength`, `direction`, and `quality` fields follow the same structure and rules as [VCV Statements](vcv-statements.md).

---

## Classification

RCV statements use the same MappableConcept classification as VCV:

```json
{
  "type": "MappableConcept",
  "conceptType": "Classification",
  "name": "Pathogenic/Likely pathogenic",
  "primaryCoding": {
    "code": "pathogenic/likely pathogenic",
    "system": "ClinVar"
  }
}
```

For somatic clinical impact (SCI) propositions, the classification label may include the tier, assertion type, and clinical significance.

`primaryCoding` (from schema 1.2.0) follows the same rules as VCV: see
[`classification.primaryCoding`](../pipeline/vcv-statements/vcv-aggregation-rules.md#classification-primarycoding).
An SCI label is coded by its tier alone, without the assertion type, significance and count
(`Tier I (Strong) - diagnostic - supports diagnosis (1)` → `tier i` / `AMP/ASCO/CAP Guidelines, 2017`).

---

## Proposition

RCV propositions are delivered across the four proposition bundle sections (`propositionPathogenicity`, `propositionOncogenicity`, `propositionSomaticClinicalImpact`, `propositionClinvarCustom`) by meaning. Each RCV statement references its proposition via `#/proposition<Meaning>/{id}`.

A resolved RCV proposition contains:

| Field | Type | Description |
| --- | --- | --- |
| `type` | string | Proposition type matching the underlying SCVs (e.g., `VariantPathogenicityProposition`) |
| `id` | string | Proposition ID (e.g., `RCV001781420-G-PATH-CP`) |
| `subject` | string | `#/variation/clinvar:{id}` reference |
| `predicate` | string | Predicate matching the underlying SCVs (e.g., `isCausalFor`) |
| `object` | string | `#/condition/clinvar.trait:{id}` or `#/conditionSet/clinvar.traitset:{id}` reference — the specific condition for this RCV |

The key difference from VCV propositions: the `object` references the specific condition for this RCV accession, sourced from the representative SCV's condition mapping. A VCV proposition with several conditions references one `OR` condition set minted for the aggregate (see [VCV Statements](vcv-statements.md#proposition)).

---

## Evidence Lines

Evidence lines work identically to VCV. The `hasEvidenceLines` field contains `#/evidenceLine/` JSON pointer references to evidence line records in the `evidenceLine` bundle section:

```json
{
  "hasEvidenceLines": [
    "#/evidenceLine/RCV001781420.1-G-PATH-CP.contributing",
    "#/evidenceLine/RCV001781420.1-G-PATH-CP.non-contributing"
  ]
}
```

At the Classification layer, evidence items within the referenced records point to SCVs via `#/scv/`. At the Priority and Aggregate Contribution layers, evidence items reference lower-level RCV groupings via `#/rcv/`.

See [VCV Evidence Lines](vcv-statements.md#evidence-lines) for the full field reference.

---

## Extensions

Extensions carry aggregate metadata not part of the GA4GH VA-Spec statement model. Each extension follows the GA4GH Extension structure: `{ "name": "<name>", "value": <value> }`. Extensions appear at two structural levels — on the top-level `Statement` and on the `classification` object.

RCV extensions follow the same patterns as [VCV extensions](vcv-statements.md#extensions). See [RCV Extensions (Pipeline)](../pipeline/rcv-statements/rcv-extensions.md) for details on how these extensions are built during pipeline processing.

### Statement Extensions

<div class="field-table" markdown>

| Extension Name | Value Type | Description |
|---|---|---|
| `clinvarReviewStatus` | `string` | The aggregate review status derived from the submission level and aggregation outcome. Same value set as [VCV Statement Extensions](vcv-statements.md#statement-extensions). Absent on the somatic priority-layer statements. |
| `clinvarRcvId` | `string` | From 1.3.0. The RCV accession without its version (e.g., `RCV001781420`). On every layer's statement. |
| `clinvarRcvVersion` | `string` | From 1.3.0. The RCV version (e.g., `1`), the number after the `.` in the statement id. Always present. |

</div>

```json
[
  {"name": "clinvarReviewStatus", "value": "criteria provided, single submitter"},
  {"name": "clinvarRcvId", "value": "RCV001781420"},
  {"name": "clinvarRcvVersion", "value": "1"}
]
```

### Classification Extensions

Extensions on the `classification` MappableConcept within the Statement.

<div class="field-table" markdown>

| Extension Name | Value Type | Description |
|---|---|---|
| `conflictingExplanation` | `string` | A formatted breakdown of conflicting classification counts (e.g., `Pathogenic(3); Likely pathogenic(2)`). Present only when the classification is conflicting. |

</div>

### SCI Classification Label Format

For somatic clinical impact (SCI) propositions, the RCV aggregate classification label includes the tier, assertion type, and clinical significance:

```text
<tier_label> - <assertion_type> - <clinical_significance> (<scv_count>)
```

Examples: `Tier I - Strong - diagnostic - supports diagnosis (1)`, `Tier II - Potential - prognostic - poor outcome (1)`

---

## Contributions { #contributions }

From 1.3.0, an RCV statement's `contributions` carry one date, when the RCV's classification of the statement's
type was last evaluated, from `rcv_accession_classification.date_last_evaluated` for the layer's statement type.
ClinVar gives an RCV no created or updated date, so `evaluated` is the only `activityType` of its
[ClinvarAggregateContribution](classes/ClinvarAggregateContribution.md). There is no
`contributor`. A statement whose RCV has no evaluated date has no `contributions`.

```json
[
  {"activityType": "evaluated", "date": "2021-03-02", "type": "Contribution"}
]
```

See [VCV Contributions](vcv-statements.md#contributions) for the VCV dates.

---

## Layer Hierarchy

RCV statements use the same multi-layer aggregation hierarchy as VCV, with condition (`trait_set_id`) as an additional grouping dimension at every layer.

| Layer | ID Format | Aggregates By | Scope |
| --- | --- | --- | --- |
| Classification | `{RCV}.{ver}-{group}-{PROP}-{level}[-{TIER}]` | Classification label within submission level | All |
| Priority | `{RCV}.{ver}-{group}-{PROP}-{level}` | Tier priority within submission level | Somatic only |
| Aggregate Contribution | `{RCV}.{ver}-{group}-{PROP}` | Submission level (winner-takes-all) | All |

Submission level ranking is `PG > EP > CP > NOCP > NOCL > FLAG`.

See [RCV Procedures](../pipeline/rcv-statements/rcv-proc.md) for implementation details.

---

## Examples

Annotated JSONC examples of RCV statement records are available in the repository:

- [RCV statement examples](https://github.com/clingen-data-model/clinvar-gkm/tree/main/examples/rcv)

---

## See Also { #see-also }

- [VCV Statements](vcv-statements.md) — the same layers, across all of a variant's conditions
- [SCV Statements](scv-statements.md) — the submissions the lowest layer cites
- [Aggregation Rules](../pipeline/vcv-statements/vcv-aggregation-rules.md) — how each layer picks its classification and [review status](../reference/glossary.md#review-status)
- [ID References](id-references.md#rcv-statement-ids) — the RCV statement id format
- [Examples](../data-access/examples.md#rcv-statements) — RCV hierarchies, germline and somatic
