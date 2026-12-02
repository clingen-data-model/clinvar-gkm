# Change Events

!!! abstract "What this page answers"
    What changed in the `scv`, `vcv` and `rcv` sections at each release, as one record per change: which record
    was added, updated, deleted, or replaced by a new ClinVar version. Read it when you follow a submission or an
    aggregate across releases, or want a weekly list of version bumps and reclassifications.

## Overview

From schema 1.3.0, every bundle has a `changeEvent` section, written last. It holds one record, a
[`ClinvarChangeEvent`](classes/ClinvarChangeEvent.md), for each record of the `scv`, `vcv` and `rcv` sections that a release added, updated,
deleted, or replaced with a new ClinVar version. A delta's manifest already counts these changes, but a new
version is a delete of the old key and an add of the new one, and nothing paired them. A `versioned` change event
names both keys, so a version bump no longer has to be found by parsing keys.

A change event says what changed, and when. It doesn't carry the record's content: to see what a
reclassification changed, look up `key` and `previous_key` in the statement sections (see
[Using change events](#using-change-events)).

---

## Record Structure { #record-structure }

A change event is closed: it has exactly these fields, and no `id`. The bundle key is its identifier.

<div class="field-table" markdown>

| Field | Type | When | Description |
| --- | --- | --- | --- |
| `release` | string, `YYYY-MM-DD` | always | The release the change was made in |
| `baseline_release` | string, `YYYY-MM-DD` | always | The release it was made against: the release before `release` |
| `section` | string | always | `scv`, `vcv` or `rcv` |
| `event` | string | always | `added`, `updated`, `versioned` or `deleted`. See [Events](#events) |
| `stable_id` | string | always | The record's key without ClinVar's version. See [Stable id and version](#stable-id-and-version) |
| `key` | string | `added`, `updated`, `versioned` | The record's key in `release` |
| `previous_key` | string | `updated`, `versioned`, `deleted` | The record's key in `baseline_release`. For `updated`, the same as `key` |
| `version` | integer | `added`, `updated`, `versioned` | The ClinVar version in `key` |
| `previous_version` | integer | `updated`, `versioned`, `deleted` | The ClinVar version in `previous_key` |

</div>

`key` and `previous_key` are plain keys, not `#/section/key` pointers: a deleted or replaced key is not in the
bundle, so a pointer to it could not resolve.

### Events { #events }

| `event` | Meaning | Manifest of the delta |
| --- | --- | --- |
| `added` | A new key: a new accession, or a new layer statement under an accession | `added` |
| `updated` | The same key, with different content | `updated` |
| `versioned` | The same `stable_id`, with a new ClinVar version: the old key was deleted and the new one added in the same release | one key in `deleted`, one in `added` |
| `deleted` | A key removed with no new version of the same `stable_id` in that release | `deleted` |

A `versioned` event replaces the delete and the add it pairs: they are not also listed as a `deleted` and an
`added` event. The delta's manifest still counts them as one delete and one add of the section.

### Key { #key }

A change event's key is `<release>/<section>/<key>`, where `<key>` is the record's `key`, or for a `deleted`
event its `previous_key`. A key names one change for all time: it matches
`^[0-9]{4}-[0-9]{2}-[0-9]{2}/(scv|vcv|rcv)/.+$`.

```text
2026-12-06/scv/clinvar.submission:SCV000024262.160
2026-12-06/vcv/VCV000183114.35-G-PATH
```

### Stable id and version { #stable-id-and-version }

`stable_id` is the record's key with ClinVar's version removed, the same value as the `stable_id` of the
history table in [Track Change Over Time](../build/track-change.md#build-the-history). For an SCV it is the
accession (the `clinvar.submission:` prefix is dropped too); for a VCV or RCV statement it is the accession with the
rest of the key, so every layer statement has its own:

| Section | Key | `stable_id` | `version` |
| --- | --- | --- | --- |
| `scv` | `clinvar.submission:SCV000024262.160` | `SCV000024262` | `160` |
| `vcv` | `VCV000183114.35-G-PATH` | `VCV000183114-G-PATH` | `35` |
| `vcv` | `VCV000183114.35-G-PATH-CP` | `VCV000183114-G-PATH-CP` | `35` |
| `rcv` | `RCV000041109.12-G-PATH-CP` | `RCV000041109-G-PATH-CP` | `12` |

The rule, as a regular expression: in `^(clinvar\.submission:)?((?:SCV|VCV|RCV)\d+)\.\d+`, replace the match
with group 2. `version` is the number the expression removes. The SCV's own `clinvarScvVersion` extension, and
the VCV and RCV `clinvarVcvVersion` and `clinvarRcvVersion` extensions, carry the same number as a string
([VCV extensions](vcv-statements.md#statement-extensions)).

---

## Examples { #examples }

The four kinds of event, as the bundle writes them (keys sorted). The values are illustrative.

A new SCV version, `.159` to `.160`:

```json
"2026-12-06/scv/clinvar.submission:SCV000024262.160": {
  "baseline_release": "2026-11-29", "event": "versioned",
  "key": "clinvar.submission:SCV000024262.160", "previous_key": "clinvar.submission:SCV000024262.159",
  "previous_version": 159, "release": "2026-12-06", "section": "scv", "stable_id": "SCV000024262", "version": 160
}
```

A VCV statement that changed without a new version:

```json
"2026-12-06/vcv/VCV000183114.35-G-PATH": {
  "baseline_release": "2026-11-29", "event": "updated",
  "key": "VCV000183114.35-G-PATH", "previous_key": "VCV000183114.35-G-PATH",
  "previous_version": 35, "release": "2026-12-06", "section": "vcv", "stable_id": "VCV000183114-G-PATH", "version": 35
}
```

A new RCV layer statement:

```json
"2026-12-06/rcv/RCV005012345.1-G-PATH-CP": {
  "baseline_release": "2026-11-29", "event": "added", "key": "RCV005012345.1-G-PATH-CP",
  "release": "2026-12-06", "section": "rcv", "stable_id": "RCV005012345-G-PATH-CP", "version": 1
}
```

A withdrawn SCV:

```json
"2026-12-06/scv/clinvar.submission:SCV000123456.3": {
  "baseline_release": "2026-11-29", "event": "deleted", "previous_key": "clinvar.submission:SCV000123456.3",
  "previous_version": 3, "release": "2026-12-06", "section": "scv", "stable_id": "SCV000123456"
}
```

---

## In Full Bundles and Deltas { #in-full-bundles-and-deltas }

The section **accumulates over the version line**:

- **A full bundle holds every change event since the line's checkpoint monthly.** The checkpoint has none, so it
  has no `changeEvent` section. Each later release adds its own events, and no event is ever updated or deleted.
- **A delta holds only its own release's events**, all as added records: in the delta's manifest,
  `sections.changeEvent` has `added` and no `updated` or `deleted`. The first delta of a line has its events
  against the checkpoint.
- **A full plus the next delta is the next full**, for this section as for every other one. Replaying deltas
  ([Rebuild a past week](../data-access/weekly-deltas.md#rebuild-a-past-week)) and keeping a copy current
  ([Keep Your Data Current](../data-access/keep-current.md)) need nothing special for it.
- **It starts again with each line.** A new line's checkpoint has no events, so the history in one line's bundles
  starts at its checkpoint. For the weeks before, use the earlier line's deltas or
  [Track Change Over Time](../build/track-change.md).

The section is small beside the statements: 5,000 to 170,000 statement changes a week so far, so roughly a million
events over a three-month line, against about 6.9 million SCVs.

---

## Using Change Events { #using-change-events }

The published Parquet set has a `changeEvent` table, one row per event, built from the newest weekly full: every
event since the line's checkpoint. The bundle key is its `id` column, and the other columns are the fields above.
The queries below run in the [DuckDB CLI](https://duckdb.org/docs/installation/) from a folder holding
`changeEvent.parquet` and, for the last one, `vcv.parquet`, downloaded from
[Parquet Files](../data-access/parquet.md#download).

How many statements took a new ClinVar version at each release:

```sql
SELECT release, section, count(*) AS versioned
FROM 'changeEvent.parquet'
WHERE event = 'versioned'
GROUP BY ALL
ORDER BY release DESC, section;
```

Every change to one VCV aggregate statement in the line, oldest first:

```sql
SELECT release, event, previous_key, key
FROM 'changeEvent.parquet'
WHERE stable_id = 'VCV000183114-G-PATH'
ORDER BY release;
```

The current record behind each of the newest release's VCV events. A `key` that is no longer in `vcv` was replaced
again in a later release:

```sql
SELECT e.event, e.key, v.classification.name AS classification
FROM 'changeEvent.parquet' e
JOIN 'vcv.parquet' v ON v.id = e.key
WHERE e.section = 'vcv'
  AND e.release = (SELECT max(release) FROM 'changeEvent.parquet');
```

A reclassification needs both versions of the record. The current full holds only the new one: compare it with
the earlier release's `vcv` or `scv` table, matching `previous_key` to that table's `id`, as the
[weekly reclassification alert](../start/what-you-can-do.md#weekly-alert) does, or keep a history table
([Track Change Over Time](../build/track-change.md)).

---

## How It Is Built { #how-it-is-built }

The procedure `gkm_change_events` reads the release's change log (`gkm_change_log`, the same rows the delta's
manifest is counted from) for the `scv`, `vcv` and `rcv` tables, pairs each delete and add of one `stable_id` as a
`versioned` event, and writes `gkm_change_event`: the baseline release's events plus this release's. More than one
delete or more than one add of a `stable_id` in one release stops the build. The export writes the table as the
`changeEvent` section ([Export & Distribute](../pipeline/export.md#step-1-export-dictionaries-to-gcs)).

---

## See Also { #see-also }

- [ClinvarChangeEvent](classes/ClinvarChangeEvent.md) — the class's schema
- [Output Format](overview.md#bundle-root) — the bundle root and its release fields
- [Weekly Deltas](../data-access/weekly-deltas.md#manifestjson) — the delta manifest and its counts
- [Track Change Over Time](../build/track-change.md) — a history table with each version's classification
- [ID References](id-references.md) — the SCV, VCV and RCV key formats
