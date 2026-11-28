# Output "Bundle" Format Overview

!!! abstract "What this page answers"
    How a ClinVar-GKM [bundle](../reference/glossary.md#bundle) is laid out: its sections, how one record points to
    another, and the schema that validates it. Read it first, before the statement and variation pages, or whenever
    you open a bundle or a Parquet table and need to know where a record lives. For the ideas behind the data, start
    with [Key Concepts](../start/concepts.md).

The ClinVar-GKM release file uses a **bundle format** — a single JSON object with named sections at the root level, after a few [root fields](#bundle-root) that say which release the file holds. A bundle is a dictionary-style approach to organizing a large amount of data across heterogeneous classes in a single file, where each section is a keyed collection of objects of the same class. The key is the object's unique identifier, and the value is the complete object.

This design eliminates duplication (a sequence reference shared by thousands of locations appears once), keeps individual objects compact, and enables efficient lookups by ID.

## Orientation { #orientation }

A bundle has up to 21 sections. Twenty hold four kinds of record, and the last, `changeEvent` (from 1.3.0),
records what changed in the statement sections. Each record names the others it depends on with a
`#/section/key` [pointer](#json-pointer-references), so a reader follows pointers from a statement down to the
sequence:

| Kind | Sections | What it holds | Points to |
| --- | --- | --- | --- |
| **Statements** | `scv`, `vcv`, `rcv` | A classification: one submission ([SCV](../reference/glossary.md#scv)), or ClinVar's aggregate for a variant ([VCV](../reference/glossary.md#vcv)) or a variant and condition ([RCV](../reference/glossary.md#rcv)) | Its proposition; its submitters; its evidence lines |
| **Evidence lines** | `evidenceLine` | The statements an aggregate counts (contributing) or sets aside (non-contributing), and an SCV's somatic evidence | The `scv`, `vcv` or `rcv` statements it cites; an SCV's line, the proposition it targets |
| **Propositions** | `propositionPathogenicity`, `propositionOncogenicity`, `propositionSomaticClinicalImpact`, `propositionClinvarCustom` | What a statement claims: a variant (`subject`) related to a condition or therapy (`object`) — see [proposition](../reference/glossary.md#proposition) | `variation`; `condition`, `conditionSet`, `therapy` or `therapyGroup` |
| **Variants and concepts** | `variation`, `allele`, `copyNumberCount`, `copyNumberChange`, `location`, `sequenceReference`, `gene`, `condition`, `conditionSet`, `therapy`, `therapyGroup`, `submitter` | The ClinVar variation as a [Cat-VRS](../reference/glossary.md#cat-vrs) categorical variant and its [VRS](../reference/glossary.md#vrs) alleles and locations; conditions and [condition sets](../reference/glossary.md#conditionset); therapies; submitters | `variation` → `allele`, `copyNumberCount`, `copyNumberChange` or `location`; those → `location` → `sequenceReference`; `variation` → `gene`; `conditionSet` → `condition` or `conditionSet` |
| **Change events** | `changeEvent` | One record per `scv`, `vcv` or `rcv` record added, updated, deleted or given a new ClinVar version, since the line's checkpoint monthly ([Change Events](change-events.md)) | Nothing: it names keys as plain strings, because a deleted key no longer resolves |

A typical path: an `scv` statement → its proposition → the `variation` it is about → that variation's `allele` →
`location` → `sequenceReference`. A `vcv` or `rcv` statement reaches its SCVs through `evidenceLine` records.
Every published bundle resolves every pointer; a [delta](../reference/glossary.md#delta) holds only the records that
changed, so some of its pointers name records in the full bundle.

---

## Bundle Root { #bundle-root }

From schema 1.3.0, a bundle says which release it holds. The root object starts with these fields, each on a line
of its own, before the first section:

| Field | Value | In |
| --- | --- | --- |
| `schema_version` | The schema the bundle conforms to, such as `1.3.0` | every bundle |
| `release` | The release whose state the bundle holds, `YYYY-MM-DD` | every published bundle, from 1.3.0 |
| `line` | The version line it was published in, such as `v1/1.3` | every published bundle, from 1.3.0 |
| `kind` | `full` or `delta` | every published bundle, from 1.3.0 |
| `baseline_release` | The release the delta was computed against, `YYYY-MM-DD` | every published delta, from 1.3.0; never in a full |

A delta's first lines:

```text
{
  "schema_version": "1.3.0",
  "release": "2026-12-06",
  "line": "v1/1.3",
  "kind": "delta",
  "baseline_release": "2026-11-29",
  "scv": {
```

- **`release` is the release date, never a month.** It is the same value as a delta manifest's `release`, a
  weekly full's `release` in `index.json`, and a monthly's `source_release`. An official monthly is a copy of the
  weekly full it was built from, so `clinvar-gkm_2026-12` says `"release": "2026-11-29"`.
- **`kind` is `full` or `delta`**, not monthly or weekly: a monthly and the weekly full it copies are the same
  bytes. A tool that loads only full bundles can refuse a delta by this field.
- **`baseline_release`** is the delta manifest's `baseline_release`: apply the delta only to a copy at that
  release.
- **In the schema the four fields are optional**, so a sub-bundle, an example fragment or a bundle of an older line
  validates without them. A full has no `baseline_release`, and a delta must have one. Every published 1.3 bundle
  is validated with all of them present ([Release Validation](../reference/release-validation.md#gates)).
- **Bundles before 1.3.0 have only `schema_version`.** For their release, look the file up in its line's
  `index.json` by its sha256.

A program that reads the bundle line by line, as the published scripts do, finds a root field with
`^  "([A-Za-z_]+)": ("[^"]*"),?$` and a section opening with `^  "([A-Za-z0-9_]+)": \{$`. It should ignore a root
field it doesn't know, apart from the ones it checks, so a later field doesn't stop it.

---

## Structure

The root object, the [root fields](#bundle-root) and then one key per section (a bundle carries only the sections
it has records for):

```json
{
  "schema_version": "1.3.0",
  "release": "2026-12-06",
  "line": "v1/1.3",
  "kind": "full",
  "sequenceReference": { "<key>": { ... }, ... },
  "location":          { "<key>": { ... }, ... },
  "allele":            { "<key>": { ... }, ... },
  "copyNumberCount":   { "<key>": { ... }, ... },
  "copyNumberChange":  { "<key>": { ... }, ... },
  "gene":              { "<key>": { ... }, ... },
  "variation":         { "<key>": { ... }, ... },
  "condition":         { "<key>": { ... }, ... },
  "conditionSet":      { "<key>": { ... }, ... },
  "therapy":           { "<key>": { ... }, ... },
  "therapyGroup":      { "<key>": { ... }, ... },
  "submitter":            { "<key>": { ... }, ... },
  "propositionPathogenicity":         { "<key>": { ... }, ... },
  "propositionOncogenicity":          { "<key>": { ... }, ... },
  "propositionSomaticClinicalImpact": { "<key>": { ... }, ... },
  "propositionClinvarCustom":         { "<key>": { ... }, ... },
  "evidenceLine":         { "<key>": { ... }, ... },
  "scv":               { "<key>": { ... }, ... },
  "vcv":               { "<key>": { ... }, ... },
  "rcv":               { "<key>": { ... }, ... },
  "changeEvent":       { "<key>": { ... }, ... }
}
```

---

## Sections

### Variation Data Sections

These sections contain the VRS and Cat-VRS variant data:

**`sequenceReference`** — Reference sequences (chromosomes, transcripts) with refget accessions, molecule type, and assembly information. Keyed by refget accession (e.g., `SQ.0iKlIQk2oZLoeOG9P1riRU6hvL5Ux8TV`).

**`location`** — Sequence locations with start/end coordinates. Each location references its sequence via `#/sequenceReference/{key}`. Keyed by VRS location ID (e.g., `ga4gh:SL.Eg_6kV6Bb4FMjm9kEolHZ_4NhU8lBEsZ`).

**`allele`** — VRS alleles with state and expressions (SPDI, HGVS, gnomAD). Each allele references its location via `#/location/{key}`. Keyed by VRS allele ID (e.g., `ga4gh:VA.ELQCnIBGqaTl0AEE0Az18XZ2cgIHAQIY`).

**`copyNumberCount`** — VRS CopyNumberCount records for copy number variants with absolute copy counts. Each references its location via `#/location/{key}`. Keyed by VRS ID.

**`copyNumberChange`** — VRS CopyNumberChange records for copy number variants with relative change types (gain, loss). Each references its location via `#/location/{key}`. Keyed by VRS ID.

**`gene`** — Gene MappableConcepts with NCBI Gene primaryCoding and HGNC mapping. Keyed by `ncbigene:{gene_id}` (e.g., `ncbigene:3077`).

**`variation`** — ClinVar variations with their defining constraints, cross-references, HGVS expressions, and gene associations. Most variations are represented as CanonicalAlleles with a defining VRS allele (via `#/allele/`); copy number variants use a defining location (via `#/location/`); complex variants use a generalized representation. Keyed by `clinvar:{variation_id}` (e.g., `clinvar:10`).

### Supporting Data Sections

These sections contain the condition, therapy, submitter, and proposition reference data:

**`condition`** — Trait and disease concepts from ClinVar, with MedGen primary coding and cross-references to OMIM, MONDO, HPO, Orphanet, and MeSH. Keyed by `clinvar.trait:{trait_id}` (e.g., `clinvar.trait:9580`).

**`conditionSet`** — Multi-condition groupings with member references (`concepts` → `#/condition/` or `#/conditionSet/`) and a membership operator (AND or OR). Keyed by `clinvar.traitset:{trait_set_id}` for a ClinVar trait set (e.g., `clinvar.traitset:1234`), or `clinvar.conditionset:vcv-{md5}` for a set minted for a VCV aggregate.

**`therapy`** — Individual drug therapies (Therapy MappableConcepts) referenced by therapeutic-response propositions. Content-addressed and deduplicated (therapies have no native ClinVar id). Keyed by `clinvar.therapy:{sha256}`.

**`therapyGroup`** — Combination (multi-drug) therapies (TherapyGroup ConceptSets) whose `concepts` reference member therapies via `#/therapy/`, with a membership operator. Content-addressed and deduplicated. Keyed by `clinvar.therapygroup:{sha256}`.

**`submitter`** — Submitting organizations with name and identifier. Keyed by `clinvar.submitter:{submitter_id}` (e.g., `clinvar.submitter:500139`).

**`propositionPathogenicity`, `propositionOncogenicity`, `propositionSomaticClinicalImpact`, `propositionClinvarCustom`** — Classification propositions defining what a statement asserts (proposition type, predicate, subject, object, qualifiers). Propositions are delivered in four sections grouped by **meaning** (what kind of claim the proposition makes), so a section holds one kind of claim at every level (SCV, VCV, RCV):

- **`propositionPathogenicity`** — `VariantPathogenicityProposition` (germline classifications); `subject` → `object` (a `#/condition/` or `#/conditionSet/`), with typed qualifiers on SCVs (`geneContextQualifier`, `modeOfInheritanceQualifier`, `penetranceQualifier`).
- **`propositionOncogenicity`** — `VariantOncogenicityProposition`; `subject` → `object` (the tumor type, a `#/condition/` or `#/conditionSet/`).
- **`propositionSomaticClinicalImpact`** — `VariantClinicalSignificanceProposition` (SCV, VCV, RCV) and the `VariantDiagnosticProposition`, `VariantPrognosticProposition` and `VariantTherapeuticResponseProposition` that SCV evidence lines target. For Therapeutic Response, `object` references the therapy (`#/therapy/` single, or `#/therapyGroup/` combination) and the condition moves to `conditionQualifier` (`#/condition/` or `#/conditionSet/`); the others point `object` at a condition.
- **`propositionClinvarCustom`** — the 9 `Clinvar*` types (e.g. `ClinvarRiskFactorProposition`, `ClinvarDrugResponseProposition`) plus `ClinvarUndefinedProposition` — open subtypes of the VA-Spec `SubjectVariantProposition` base, each carrying its own real `type` name; `subject` → `object` with typed qualifiers (`geneContextQualifier`, `modeOfInheritanceQualifier`, `penetranceQualifier`).

Each contains the SCV, VCV, and RCV propositions of its kind. Keyed by proposition ID (e.g., `SCV001234567-PATH` for SCVs, `VCV000012582-G-PATH-CP` for VCVs). A `#/proposition<Meaning>/{id}` pointer names the exact section a proposition lives in; the section is a function of the proposition `type` alone.

### Statement Sections

These sections contain the classification statements:

**`evidenceLine`** — Evidence line records referenced by statements via `hasEvidenceLines` arrays of `#/evidenceLine/` pointers. Merges SCV, VCV, and RCV evidence lines into a single section: somatic clinical impact SCV evidence lines are keyed `clinvar.submission:{scv_id}.{version}`, and VCV and RCV evidence lines are keyed by their statement id plus `.contributing` or `.non-contributing`.

**`scv`** — Submitted classification statements. Each SCV carries a classification, strength, direction, proposition reference, contributions (with submitter references), evidence line references, citations, assertion method, and extensions with submitted condition provenance. Keyed by `clinvar.submission:{scv_id}.{version}`.

**`vcv`** — Variation-level aggregate classification statements. VCVs aggregate SCVs across a variation by classification, priority (somatic tiers), and submission level contribution. Evidence line references point to records in `#/evidenceLine/`. Keyed by the VCV layer ID.

**`rcv`** — Condition-level aggregate classification statements. RCVs follow the same aggregation structure as VCVs but are scoped to a specific RCV accession (variation + condition). Evidence line references point to records in `#/evidenceLine/`.

From 1.3.0, VCV and RCV statements carry their accession and version in extensions (`clinvarVcvId`, `clinvarVcvVersion`, `clinvarRcvId`, `clinvarRcvVersion`) and their dates in `contributions`, as SCVs do; see [VCV Statements](vcv-statements.md#contributions) and [RCV Statements](rcv-statements.md#contributions).

### Change Event Section

**`changeEvent`** — From 1.3.0, written last. One [`ClinvarChangeEvent`](classes/ClinvarChangeEvent.md) per `scv`, `vcv` or `rcv` record that a release added, updated, deleted, or replaced with a new ClinVar version (`versioned`, which names both the old and the new key). A full bundle holds every event since its line's checkpoint monthly; a delta holds its own release's. Keyed `<release>/<section>/<key>` (e.g. `2026-12-06/scv/clinvar.submission:SCV000024262.160`). See [Change Events](change-events.md).

---

## JSON Pointer References

Objects reference each other using `#/{section}/{key}` strings instead of embedding full objects inline. This keeps the file compact and enables consumers to resolve references by looking up the key in the named section.

### Reference Patterns

| Pattern | Example | Resolves To |
| --- | --- | --- |
| `#/sequenceReference/{key}` | `#/sequenceReference/SQ.0iKlIQk2oZLoeOG9P1riRU6hvL5Ux8TV` | Sequence reference object |
| `#/location/{key}` | `#/location/ga4gh:SL.Eg_6kV6Bb4FMjm9kEolHZ_4NhU8lBEsZ` | Sequence location object |
| `#/allele/{key}` | `#/allele/ga4gh:VA.ELQCnIBGqaTl0AEE0Az18XZ2cgIHAQIY` | VRS allele object |
| `#/gene/{key}` | `#/gene/ncbigene:3077` | Gene object |
| `#/variation/{key}` | `#/variation/clinvar:10` | Categorical variant object |
| `#/condition/{key}` | `#/condition/clinvar.trait:9580` | Condition object |
| `#/conditionSet/{key}` | `#/conditionSet/clinvar.traitset:1234` | Condition set object |
| `#/submitter/{key}` | `#/submitter/clinvar.submitter:500139` | Submitter object |
| `#/propositionPathogenicity/{key}` | `#/propositionPathogenicity/SCV001234567-PATH` | Proposition object (pathogenicity) |
| `#/propositionOncogenicity/{key}` | `#/propositionOncogenicity/SCV002345678-ONCO` | Proposition object (oncogenicity) |
| `#/propositionSomaticClinicalImpact/{key}` | `#/propositionSomaticClinicalImpact/SCV003456789-TR` | Proposition object (somatic clinical impact) |
| `#/propositionClinvarCustom/{key}` | `#/propositionClinvarCustom/SCV004567890-RF` | Proposition object (ClinVar custom) |
| `#/scv/{key}` | `#/scv/clinvar.submission:SCV001234567.1` | SCV statement object |
| `#/vcv/{key}` | `#/vcv/VCV000012582.63-G-PATH-CP` | VCV statement object |
| `#/rcv/{key}` | `#/rcv/RCV000012345.8-G-PATH-CP` | RCV statement object |

### Resolving References

To resolve a reference string like `#/allele/ga4gh:VA.abc123`:

1. Split on `/` — the second segment is the section name (`allele`), the third is the key (`ga4gh:VA.abc123`)
2. Look up the key in the named section of the root object
3. The value at that key is the resolved object

### Reference Depth

References are **one level deep** — a resolved object may itself contain references, but those are always to other root-level sections, never nested references within references. A consumer can fully resolve any object by following at most 2-3 hops (e.g., variation → allele → location → sequenceReference).

---

## MappableConcept Pattern

Several fields across statements use a **MappableConcept** structure — a typed object with a display name, optional primary coding, and optional extensions:

```json
{
  "conceptType": "Classification",
  "name": "Pathogenic",
  "primaryCoding": {
    "code": "pathogenic",
    "system": "ACMG Guidelines, 2015"
  },
  "extensions": [ ... ]
}
```

Fields that use this pattern:

- **`classification`** — the clinical significance label (`conceptType: "Classification"`)
- **`strength`** — the evidence strength (`conceptType: "Strength"`)
- **`quality`** — the quality of the assessment, from the review status or submission level (`conceptType: "Quality"`)
- **`evidenceOutcome`** — the evidence line outcome (`conceptType: "Outcome"`)
- **`strengthOfEvidenceProvided`** — the evidence line strength (`conceptType: "Strength"`)

The `conceptType` identifies the kind of concept. The `name` is the human-readable display value. The `primaryCoding` provides a machine-readable code and system when available. SCV classifications and strengths and VCV/RCV classifications may carry `primaryCoding`; an SCV classification's coding also carries the term's canonical `name` where the guideline defines one (`Tier I` for the AMP/ASCO/CAP code `tier i`). Aggregate VCV/RCV strengths, qualities, evidence outcomes, and evidence line strengths have only `conceptType` and `name` (plus extensions where their class defines them). Each field's ClinVar profile is listed on its [Data Model](classes/index.md) class page.

---

## Bundle Schema

The bundle structure described above is formalized as a JSON Schema, authored to the
[GKM Starter Kit](https://ga4gh.github.io/gkm-starter-kit/) bundle-schema conventions:

**JSON Schema:** [clinvar-gkm-bundle.schema.json](https://github.com/clingen-data-model/clinvar-gkm/blob/main/schema/clinvar-gkm/clinvar-gkm-bundle.schema.json){ target=_blank }

- **Draft 2020-12**, root `type: object` — each root property is one of the bundle sections or one of the
  [root fields](#bundle-root) (`schema_version` and, from 1.3.0, `release`, `line`, `kind` and
  `baseline_release`), and `additionalProperties: false` rejects anything else.
- Each section is a keyed map whose keys must match the **exact id format** the pipeline builds
  (`patternProperties` — for example `^ga4gh:VA\.[0-9A-Za-z_-]{32}$` for `allele` and
  `^clinvar\.submission:SCV[0-9]{9}\.[0-9]+$` for `scv`), and whose values `$ref` a **ClinVar profile**
  by **versioned [W3ID](https://w3id.org/) URI** — `ClinvarAllele`, `ClinvarCondition`,
  `ClinvarScvStatement`, the `ClinvarVariant*Proposition` profiles, and so on. Every section points at a
  ClinVar profile; the `evidenceLine` section picks `ClinvarSomaticEvidenceLine` or
  `ClinvarAggregateEvidenceLine` by key. An `scv` record whose `proposition` points into
  `propositionPathogenicity`, `propositionOncogenicity` or `propositionSomaticClinicalImpact` is also held to
  [`ClinvarScvPathogenicityStatement`](classes/ClinvarScvPathogenicityStatement.md),
  [`ClinvarScvOncogenicityStatement`](classes/ClinvarScvOncogenicityStatement.md) or
  [`ClinvarScvClinicalSignificanceStatement`](classes/ClinvarScvClinicalSignificanceStatement.md); other SCVs
  are held to `ClinvarScvStatement` only.
- No section is individually required, so the **same schema validates a monthly full bundle, a weekly
  delta, and a sub-bundle extract** — each carries only the sections it touches.

Each ClinVar profile is its GA4GH class narrowed to exactly what the pipeline writes, so a record that
validates is also a valid GA4GH record. [An Implementation Schema](classes/index.md#an-implementation-schema)
explains the narrowing and its rules.

The schema constrains the bundle's *shape* (which sections may appear, how their keys are formed, and
what each value validates against). The starter-kit's companion invariant — that every `#/section/key`
pointer resolves within the bundle — is a producer-side guarantee, not expressible in JSON Schema alone.

### Validating with the GKM Toolkit

The [GKM Toolkit](https://ga4gh.github.io/gkm-starter-kit/latest/tools/gkm-toolkit/) (`ga4gh.gkm`) validates a
bundle against this schema when you supply the ClinVar-GKM schemas and the GA4GH schemas they reference, as a
`validator=` for `validate_bundle_schema`. Every published bundle is validated this way before release
([Release Validation](../reference/release-validation.md)); [Working in Python](../working-in-python.md#validate-a-bundle)
shows the code. The toolkit's loader (`load_bundle`, `resolve`, `export`) needs
[upstream updates](../working-in-python.md#loading-bundles) before it reads ClinVar-GKM bundles.

---

## Parquet Output

In addition to the JSON bundle, the latest release is published as **typed Parquet files**, one per bundle section (21 tables from 1.3.0, 20 before), plus a small `root_values` table holding the bundle's `release`, `line` and `kind`. They are built from the published bundle by [`gkm-bundle-parquet`](https://github.com/clingen-data-model/gkm-bundle-parquet) 2.0.0, not by the assembler. Every property of a record is a typed column, named after the bundle property, with references as bare ids, which makes them suitable for analytical workloads, DuckDB, pandas, or Apache Spark. The tables hold the records without loss: the tool rebuilds the bundle's records from them.

See [Export & Distribute](../pipeline/export.md#step-5-build-and-publish-the-latest-parquet) for how the Parquet files are produced (derived from the bundle, latest release only). To query them — every table's columns, how the tables join, and runnable recipes — see [Query the Data](../parquet/index.md).

---

## Inlining References

A `#/section/key` reference resolves with one dictionary lookup in the bundle; [ID References](id-references.md#resolution-example)
shows a small `resolve()` helper, and [Working in Python](../working-in-python.md#load-a-bundle-and-follow-pointers)
follows a statement down to its sequence reference. The GKM Toolkit's
[`Bundle.export()`](https://ga4gh.github.io/gkm-starter-kit/latest/tools/gkm-toolkit/api/containers/) inlines
references for the bundles it can load; its loader does not yet read ClinVar-GKM 1.1.0 bundles
(see [Loading bundles](../working-in-python.md#loading-bundles)).

---

## See Also { #see-also }

- [Key Concepts](../start/concepts.md) — the ideas behind statements, propositions and variations
- [Variations](cat-vrs.md) — the `variation` section and its VRS records
- [SCV Statements](scv-statements.md), [VCV Statements](vcv-statements.md), [RCV Statements](rcv-statements.md) — the three statement sections
- [ID References](id-references.md) — every identifier format and pointer pattern, with a resolver
- [Change Events](change-events.md) — the `changeEvent` section: what changed in the statement sections, release by release
- [Examples](../data-access/examples.md) — real records, with an annotated walk-through
- [Where a Value Comes From](../pipeline/value-provenance.md) — each field traced back to ClinVar's XML
