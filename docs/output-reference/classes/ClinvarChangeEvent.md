# ClinvarChangeEvent

!!! note "Trial Use"

    May change in future releases. See the [GKM Maturity Model](https://vrs.ga4gh.org/en/2.1/appendices/maturity_model.html){ target=_blank rel=noopener }.

A change to a record of the scv, vcv or rcv section between a release and its baseline release. A version bump (a record deleted and one added in the same section with the same stable id) is one 'versioned' event, not a delete and an add. The keys are bundle keys as plain strings, not '#/' pointers: a deleted key does not resolve. Its key in the changeEvent section is '<release>/<section>/<key>', with the old key for a delete.

**JSON Schema:** [ClinvarChangeEvent](https://github.com/clingen-data-model/clinvar-gkm/blob/main/schema/clinvar-gkm/json/ClinvarChangeEvent){ target=_blank }

## Information Model

| Field | Type | Limits | Description |
| --- | --- | --- | --- |
| `release` | `string`<br>pattern `^\d{4}-\d{2}-\d{2}$` | 1..1 | The release (YYYY-MM-DD) that made the change. |
| `baseline_release` | `string`<br>pattern `^\d{4}-\d{2}-\d{2}$` | 1..1 | The release (YYYY-MM-DD) the change is against. |
| `section` | `string`<br>one of `scv`, `vcv`, `rcv` | 1..1 | The bundle section of the changed record. |
| `event` | `string`<br>one of `added`, `updated`, `versioned`, `deleted` | 1..1 | What changed: a record added, a record updated in place (same key), a record replaced by a new version of itself, or a record deleted. |
| `stable_id` | `string` | 1..1 | The record's accession without its version or namespace, the rest of the key kept (e.g. 'SCV000024262' for 'clinvar.submission:SCV000024262.158'). |
| `key` | `string` | 0..1 | The record's key in this release. Absent for a delete. |
| `previous_key` | `string` | 0..1 | The record's key in the baseline release (the same as key for an update). Absent for an add. |
| `version` | `integer` | 0..1 | The version in key. Absent for a delete. |
| `previous_version` | `integer` | 0..1 | The version in previous_key. Absent for an add. |

