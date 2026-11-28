# ClinvarAggregateContribution

!!! note "Trial Use"

    May change in future releases. See the [GKM Maturity Model](https://vrs.ga4gh.org/en/2.1/appendices/maturity_model.html){ target=_blank rel=noopener }.

A Contribution on a ClinVar VCV or RCV record: when ClinVar created, updated or last evaluated the record, with the date. No contributor, id, name, description, aliases or extensions.

**JSON Schema:** [ClinvarAggregateContribution](https://github.com/clingen-data-model/clinvar-gkm/blob/main/schema/clinvar-gkm/json/ClinvarAggregateContribution){ target=_blank }

Some ClinvarAggregateContribution attributes are inherited from [Contribution](https://va-spec.ga4gh.org/en/1.1.0/core-information-model/entities/contribution.html#contribution){ target=_blank rel=noopener }.

## Information Model

| Field | Type | Limits | Description |
| --- | --- | --- | --- |
| `type` | `string`<br>`Contribution` | 1..1 | MUST be "Contribution". |
| `activityType` | `string`<br>one of `created`, `updated`, `evaluated` | 1..1 | What happened to the record on the date: ClinVar created it, last updated it, or its classification was last evaluated. |
| `date` | [datetime](https://va-spec.ga4gh.org/en/1.1.0/core-information-model/data-types.html#datetime){ target=_blank rel=noopener } | 1..1 | When the contributing activity was completed. |

**Not used by ClinVar-GKM:** `id`, `name`, `description`, `aliases`, `extensions`, `contributor`. The GA4GH base class defines these properties, but this profile forbids them (`false`), so they never appear in ClinVar-GKM bundles.

