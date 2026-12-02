# Glossary

Key terms, acronyms, and concepts used throughout the ClinVar-GKM documentation.

---

## Standards and Organizations

<a id="ga4gh"></a>**GA4GH** (Global Alliance for Genomics and Health)
:   International consortium developing standards for genomic data representation and exchange.

<a id="gks"></a>**GKS** (Genomic Knowledge Standards)
:   The GA4GH workstream that develops standards for representing genomic knowledge. Its schema set is referred to in this project as GKM (see below).

<a id="gkm"></a>**GKM** (Genomic Knowledge Model)
:   The set of GA4GH GKS schemas — VRS, Cat-VRS, VA-Spec, and gkm-core — that ClinVar-GKM transforms ClinVar data into. Also the project's name and output brand.

<a id="vrs"></a>**VRS** (Variation Representation Specification)
:   GA4GH standard for normalized, computable variant identifiers. Defines how variants are represented with sequence references, locations, and states.

<a id="cat-vrs"></a>**Cat-VRS** (Categorical Variation Representation Specification)
:   GA4GH standard for categorical variant representations that group variants at a higher level — CanonicalAlleles, CategoricalCnvChange, CategoricalCnvCount.

<a id="va-spec"></a>**VA-Spec** (Variant Annotation Specification)
:   GA4GH standard for variant annotation statements. Defines the Statement, Proposition, and EvidenceLine structures used by SCV and VCV outputs.

**ACMG** (American College of Medical Genetics and Genomics)
:   Organization that publishes pathogenicity classification guidelines (2015, v4) used by ClinVar submitters.

**AMP/ASCO/CAP**
:   Association for Molecular Pathology / American Society of Clinical Oncology / College of American Pathologists. Published somatic clinical impact tiering guidelines (Tier I-IV).

**SVCv4**
:   The ACMG/AMP/CAP/ClinGen SVCv4.0 classification guidelines, which divide Uncertain significance into VUS-high, VUS-mid and VUS-low. ClinVar-GKM codes these classifications, and their strengths `high`, `mid` and `low`, under the system `ACMG/AMP/CAP/ClinGen SVCv4.0`.

---

## ClinVar Concepts

<a id="clinvar"></a>**ClinVar**
:   NCBI database of variant submissions and aggregate classifications from clinical, research, and community sources.

<a id="scv"></a>**SCV** (ClinVar does not expand the letters)
:   The accession ClinVar assigns to one submitted record: in ClinVar's words, "the submitted interpretation of the variation-condition relationship" from one submitter ([ClinVar FTP README](https://ftp.ncbi.nlm.nih.gov/pub/clinvar/README.txt)). Each SCV carries one classification for one variant and condition combination, and is versioned (`SCV000184036.1`) so that updates are tracked.

<a id="vcv"></a>**VCV** (Variation in ClinVar)
:   The accession for the variant-level record: submissions about the same variant (ClinVar Variation ID) are "aggregated in a 'Variation in ClinVar' record and assigned an accession number prefixed with VCV" ([Landrum et al. 2018](https://pmc.ncbi.nlm.nih.gov/articles/PMC5753237/)). The digits are the Variation ID padded to nine (`VCV000096923`); the version (`.19`) increments when an underlying SCV changes. The VCV is ClinVar's default web display.

<a id="rcv"></a>**RCV** (Reference ClinVar)
:   The accession for a variant-condition pair: "Submissions for the same variant and condition from multiple submitters are aggregated into a reference ClinVar record which is assigned an accession number beginning with the prefix RCV" ([Landrum et al. 2016](https://pmc.ncbi.nlm.nih.gov/articles/PMC4702865/)). ClinVar still publishes RCV accessions and a separate RCV XML release; ClinVar-GKM represents each as an RCV statement.

<a id="trait"></a>**Trait** (ClinVar terminology)
:   A disease, phenotype, or finding associated with a variant submission. In GKS output, this is termed "Condition."

<a id="traitset"></a>**TraitSet**
:   A group of traits with a membership operator. In GKS output, this is termed "ConditionSet."

<a id="variation"></a>**Variation** (ClinVar Variation ID)
:   ClinVar's record of one variant, identified by its Variation ID: a single allele, a copy number variant, or a haplotype or genotype. In the bundle each is a CategoricalVariant keyed `clinvar:{variation_id}` in the `variation` section. See [Variations](../output-reference/cat-vrs.md).

<a id="condition"></a>**Condition**
:   A ClinVar trait in the bundle: a MappableConcept in the `condition` section keyed `clinvar.trait:{trait_id}`, with a MedGen `primaryCoding` and `mappings` to other disease and phenotype vocabularies.

<a id="submitted-condition"></a>**Submitted condition**
:   The condition as the submitter named or coded it on an SCV. The SCV's `submittedCondition` (one condition) or `submittedConditionSet` (several) extension records it and how ClinVar's trait mapping resolved it to a `clinvar.trait:{id}`. See [SubmittedCondition](../output-reference/scv-statements.md#submittedcondition).

<a id="review-status"></a>**Review Status**
:   Star levels (0-4) indicating submission confidence. Determines how submissions are ranked during aggregation. See [Review Status](../profiles/review-status.md).

---

## Submission Levels

<a id="submission-level"></a>**Submission Level**
:   Classification of SCV authority and review rigor. Determines aggregation logic and review status derivation.

**PG** (Practice Guideline)
:   Submission level rank 4 (4 stars). Published practice guidelines from authoritative bodies.

**EP** (Expert Panel)
:   Submission level rank 3 (3 stars). Classifications reviewed and approved by expert panels.

**CP** (Criteria Provided)
:   Submission level rank 1 (1 star). Submitter provided documented criteria for their classification.

**NOCP** (No Assertion Criteria Provided)
:   Submission level rank 0 (0 stars). Classification submitted without documented criteria.

**NOCL** (No Classification Provided)
:   Submission level rank -1 (0 stars). Submission present but no classification was given.

**FLAG** (Flagged Submission)
:   Submission level rank -3 (0 stars). Submission flagged by ClinVar for quality concerns.

---

## Data Model

<a id="statement"></a>**Statement** (VA-Spec)
:   A complete assertion containing classification, proposition, evidence, contributions, and metadata. SCV, VCV and RCV records are all Statements.

<a id="proposition"></a>**Proposition** (VA-Spec)
:   The core claim being asserted. Contains a subject (variant), predicate (relationship), object (condition/therapy), and optional qualifiers.

<a id="evidenceline"></a>**EvidenceLine** (VA-Spec)
:   Links a proposition to evidence items with direction and strength assessments. Evidence lines are stored in the `evidenceLine` bundle section and referenced from all statement levels via `hasEvidenceLines` arrays of `#/evidenceLine/` JSON pointer strings.

<a id="categoricalvariant"></a>**CategoricalVariant** (Cat-VRS)
:   Higher-level grouping that associates a ClinVar variation with its resolved VRS representation. Types: CanonicalAllele, CategoricalCnvChange, CategoricalCnvCount.

<a id="mappableconcept"></a>**MappableConcept**
:   A single concept with `conceptType`, `name`, and optional `extension` array. Used for single-label classifications and single-condition `object` values.

<a id="conceptset"></a>**ConceptSet**
:   A structured group of concepts with `type` (`ConceptSet`), a `concepts` array, `conceptSetType`, and `membershipOperator`. Used for multi-condition `object` values (OR operator for VCV with multiple distinct conditions; AND operator for RCV conditionSets).

<a id="conditionset"></a>**conditionSet** (bundle section)
:   The bundle section of condition ConceptSets. A ClinVar trait set is keyed `clinvar.traitset:{trait_set_id}`, and its `membershipOperator` (`AND` or `OR`) follows the relationship of its traits (see [Condition Sets](../pipeline/conditions-and-traits/condition-sets.md)); a set minted for a VCV aggregate whose contributing SCVs name several conditions is keyed `clinvar.conditionset:vcv-{md5}` and joins them with `OR`. Members are `#/condition/` or `#/conditionSet/` references.

<a id="constraint"></a>**Constraint** (Cat-VRS)
:   Defining relationship between a categorical variant and its VRS representation. Types: DefiningAlleleConstraint, DefiningLocationConstraint, CopyChangeConstraint, CopyCountConstraint.

<a id="extension"></a>**Extension**
:   Name/value pair carrying metadata not part of core GA4GH specifications but essential for interpreting the data. Present on statements, classifications, propositions, conditions, and categorical variants.

---

## Proposition Types

**VariantPathogenicityProposition**
:   Proposition type for germline pathogenicity assertions. Predicate: `isCausalFor`. Statement type G.01.

**VariantOncogenicityProposition**
:   Proposition type for oncogenicity assertions. Predicate: `isOncogenicFor`. Statement type O.10.

**VariantClinicalSignificanceProposition**
:   Proposition type for somatic clinical significance (AMP/ASCO/CAP tiering). Predicate: `hasClinicalSignificanceFor`. Statement type S.11.

**VariantTherapeuticResponseProposition**
:   Proposition type for therapeutic response assertions. Predicate: `predictsSensitivityTo`. Statement type S.12.

**VariantDiagnosticProposition**
:   Proposition type for diagnostic assertions. Statement type S.13.

**VariantPrognosticProposition**
:   Proposition type for prognostic assertions. Statement type S.14.

**ClinVar\*Proposition**
:   Custom proposition types for the ClinVar germline statement types that VA-Spec does not define, all in the `propositionClinvarCustom` bundle section: `ClinvarDrugResponseProposition` (DR), `ClinvarRiskFactorProposition` (RF), `ClinvarProtectiveProposition` (PROTECT), `ClinvarAffectsProposition` (AFF), `ClinvarAssociationProposition` (ASSOC), `ClinvarConfersSensitivityProposition` (CS), `ClinvarOtherProposition` (OTH), `ClinvarNotProvidedProposition` (NP), `ClinvarConflictingDataFromSubmitterProposition` (CDFS) and `ClinvarUndefinedProposition` (UNDEF). See [Propositions](../output-reference/classes/propositions.md).

---

## Classification Terms

<a id="quality"></a>**Quality**
:   Statement-level attribute (`Statement.quality`, va-spec 2026-09) indicating the submission level — a review-status/trust rating. A Concept struct with `conceptType: "Quality"` and `name` set to the submission level label (e.g., `"criteria provided"`, `"expert panel"`). Present on SCV and aggregate (VCV/RCV) statements. Replaces the former `confidence` attribute.

<a id="direction"></a>**Direction**
:   Whether evidence supports or disputes a proposition. Values: `supports`, `disputes`, `neutral`. On aggregate statements, the direction ClinVar's lookup gives the classification label (multi-SCV groups, priority and aggregate layers; for a label the lookup lacks, `neutral` for a conflicting label or the FLAG label, and for a combination the direction its SCVs share, else `supports`) or passed through from the contributing SCV (single-SCV classification groups).

<a id="strength"></a>**Strength**
:   Evidence strength level. Values: `definitive`, `likely`, `strong`, `potential`, and `high`, `mid`, `low` for the VUS sub-tiers. An SCV strength is coded in its classification's system. Omitted (null) when not applicable. On aggregate statements, the strength ClinVar's lookup gives the classification label (multi-SCV groups, priority and aggregate layers) or passed through from the contributing SCV (single-SCV classification groups).

**Tier I** / **Tier II** / **Tier III** / **Tier IV**
:   Somatic clinical impact classification levels. Tier I (Strong) and Tier II (Potential) require paired sub-statements. Tier III (Unknown) and Tier IV (Benign/Likely benign) do not. An SCV codes them `tier i` to `tier iv` under `AMP/ASCO/CAP Guidelines, 2017`, with the canonical name (`Tier I`) on the coding's `name`.

**Concordant**
:   All contributing SCVs for a variant share the same classification. Produces a single aggregate label.

**Conflicting**
:   Contributing SCVs have different classifications. Produces a "Conflicting classifications of..." label with a `conflictingExplanation` extension.

---

## Qualifier Types

<a id="gene-context-qualifier"></a>**Gene Context Qualifier**
:   Proposition qualifier restricting an assertion to a specific gene. Contains NCBI Gene identifier and HGNC mappings.

**geneContextSource**
:   Extension on every SCV gene context qualifier, from 1.1.0, saying where its gene came from: `submittedSymbolMatches`, `submittedSymbolDiffers`, `inferredFromVariant` or `submittedNotNormalized`. See the [gene context FAQ](faq.md#where-does-an-scv-propositions-gene-context-come-from).

**Mode of Inheritance Qualifier**
:   Proposition qualifier specifying inheritance pattern (e.g., autosomal dominant, X-linked). Maps to HPO terms.

**Penetrance Qualifier**
:   Proposition qualifier indicating penetrance level for pathogenic or risk allele classifications. Values: `low`, `risk`.

---

## VCV Aggregation

<a id="aggregation"></a>**Aggregation**
:   Process of combining multiple SCV submissions into higher-order VCV statements following submission-level-specific logic.

**Winner-Takes-All**
:   Aggregation strategy at the Aggregate Contribution Layer where the highest-ranked submission level's classification becomes the aggregate result. Lower-ranked levels become non-contributing.

**Contributing Submission**
:   Submission whose review status is highest-ranked within an aggregation group. Directly reflected in the aggregate classification.

**Non-Contributing Submission**
:   Submission ranked lower than the contributing submission. Preserved in the evidence structure but not reflected in the aggregate label.

**Grouping Layer**
:   First conceptual aggregation layer. Consists of Classification Grouping and Priority Grouping steps. Produces initial aggregation of SCVs into groups by submission level.

**Classification Grouping** (Grouping Layer)
:   First step of the Grouping Layer. Groups SCVs by variation + statement group + proposition type + submission level [+ tier]. Applies submission-level-specific classification and conflict detection logic.

**Priority Grouping** (Grouping Layer)
:   Second step of the Grouping Layer (somatic sci only). Aggregates tier-level groups within each submission level.

**Aggregate Contribution Layer**
:   Second and final aggregation layer. Applies winner-takes-all ranking across submission levels. Terminal layer for both germline and somatic statements.

**Aggregate Review Status**
:   Final review status of a VCV statement derived from submission level and aggregation outcome. See [Aggregate Review Status](../pipeline/vcv-statements/vcv-aggregation-rules.md#aggregate-review-status).

---

## Classification Attributes (VCV/RCV)

**classification**
:   VCV/RCV statement-level classification attribute. Contains a single aggregate label with optional `conflictingExplanation` extension. The classification lives only on the statement, not on the proposition.

**object**
:   VCV/RCV proposition attribute. Contains the unique condition(s) associated with the aggregate statement. For VCV, this is a single MappableConcept or an OR ConceptSet of distinct conditions from contributing SCVs. For RCV, this is the condition sourced from `gkm_scv_condition_sets` — either a `Condition` MappableConcept or a `ConditionSet` ConceptSet. Extensions excluded.

---

## Identifier Formats

**clinvar:{variation_id}**
:   ClinVar variation identifier. References a CategoricalVariant record in the `variation` bundle section. Example: `clinvar:12582`.

**clinvar.submission:SCV{id}.{version}**
:   SCV submission identifier with version. References an SCV Statement record in the `scv` bundle section. Example: `clinvar.submission:SCV001571657.2`.

**clinvar.submitter:{submitter_id}**
:   Submitter organization identifier. References a submitter record in the `submitter` bundle section. Example: `clinvar.submitter:508027`.

**clinvar.trait:{trait_id}**
:   Condition/trait identifier. References a condition record in the `condition` bundle section. Example: `clinvar.trait:9580`.

**clinvar.traitset:{trait_set_id}**
:   Condition set identifier. References a condition set in the `conditionSet` bundle section. Example: `clinvar.traitset:1234`.

<a id="vrs-identifier"></a>**ga4gh:{type}.{digest}**
:   VRS identity digest. References alleles or locations in the corresponding bundle sections. Example: `ga4gh:VA.xXBYkzzu1AH0oyMKlbBtP2`.

---

## Output Format

<a id="bundle"></a>**Bundle**
:   A JSON file containing all data for a ClinVar release, organized as named sections at the root level. Each section is a keyed collection of objects of the same class, where the key is the object's unique identifier. Objects reference each other using `#/` JSON pointer strings. Typed Parquet files derived from the bundle are published for the latest release only.

<a id="bundle-section"></a>**Bundle Section**
:   A named top-level key in the bundle file (e.g., `variation`, `scv`, `propositionPathogenicity`) containing a keyed collection of objects.

<a id="root-fields"></a>**Root fields**
:   The top-level keys of a bundle that are not sections: `schema_version` and, from 1.3.0, `release`, `line`, `kind` and, in a delta, `baseline_release`. They say which schema, release and line a file holds, and whether it is a full or a delta. See [Bundle Root](../output-reference/overview.md#bundle-root).

<a id="change-event"></a>**Change event**
:   From 1.3.0, a record of the `changeEvent` section: one `scv`, `vcv` or `rcv` record that a release `added`, `updated`, `deleted`, or replaced with a new ClinVar version (`versioned`, naming the old and the new key). A full bundle holds the events of its line since the checkpoint monthly. See [Change Events](../output-reference/change-events.md).

<a id="json-pointer-reference"></a>**JSON Pointer Reference**
:   A `#/{section}/{key}` string used to reference an object in another bundle section. Example: `#/allele/ga4gh:VA.abc123` resolves to the allele with that key in the `allele` section.

---

## Releases and Distribution

**Official monthly full**
:   The full bundle `clinvar-gkm_YYYY-MM.json.gz`, published once a month for ClinVar's `ClinVarVCVRelease_YYYY-MM`, built from the most recent weekly release before ClinVar's monthly cut. See [How Releases Work](../data-access/release-model.md).

**Weekly full**
:   The full bundle of one weekly release, `weekly/clinvar-gkm_YYYY-MMDD.json.gz`, published for every release and kept for the current month only.

<a id="delta"></a>**Delta**
:   The records added or updated since the prior release, `clinvar-gkm-delta_YYYY-MMDD.json.gz`, with a manifest listing per-section adds, updates and deletes. From 1.3.0 its root says `"kind": "delta"` and names its `baseline_release`, and its `changeEvent` section lists the release's changes to the statement sections. See [Weekly Deltas](../data-access/weekly-deltas.md).

**`baseline_release`**
:   The release a delta was computed against: in the delta manifest and, from 1.3.0, in the delta bundle's root. A delta applies only to a copy at that release.

**`00-latest`**
:   The stable filenames that always hold the newest file of a kind: `clinvar-gkm_00-latest.json.gz` (newest official monthly) and `weekly/clinvar-gkm_00-latest_weekly.json.gz` (newest weekly full).

**`source_release`**
:   In a line's `index.json`, the ClinVar weekly release a monthly full, or the Parquet set, was built from. From 1.3.0 a monthly's root `release` has the same value.

**Version line**
:   The folder `v{major}/{major}.{minor}/` (e.g. `v1/1.2/`) that holds every release of one schema MINOR version, with its own `index.json` and feed. A line is `current` or `frozen`. See [Versioning & Releases](versioning.md).

---

## Technical Terms

**Null Stripping**
:   Technique where null-valued fields and empty arrays are omitted from JSON output via `JSON_STRIP_NULLS(remove_empty => TRUE)`.

**By-Reference Format**
:   JSON structure where related objects are referenced by ID rather than embedded inline. Reduces duplication when many statements reference the same variant.

<a id="hgvs"></a>**HGVS**
:   The Human Genome Variation Society's nomenclature for sequence variants, such as `NM_006269.2:c.2238_2239del`. ClinVar's HGVS expressions are in a variation's `clinvarHgvsList` extension, and an allele's genomic `hgvs.g` expression in its `expressions`.

<a id="spdi"></a>**SPDI**
:   NCBI's Sequence, Position, Deletion, Insertion notation for a variant, such as `NC_000008.11:54626117:AAAA:AA`. An allele's `expressions` carry it with `syntax: "spdi"`, alongside its `hgvs.g` and `gnomad` (VCF-style chromosome-position-reference-alternate) expressions.

**Inline Format**
:   JSON structure where related objects are fully embedded within the parent. Self-contained — each record has all data needed for interpretation.

**JSON Pointer**
:   Standard format (RFC 6901) for referencing JSON values. ClinVar-GKM bundles use `#/{section}/{id}` pointers to link records across sections (e.g., `#/variation/clinvar:12582`); see [ID References](../output-reference/id-references.md).

**BigQuery**
:   Google Cloud Platform data warehouse used for all ClinVar-GKM SQL procedures and table storage.

**Stored Procedure**
:   BigQuery SQL routine executing a specific pipeline step (e.g., `gkm_catvar_proc`, `gkm_vcv_proc`).

---

## External Databases

**MedGen**
:   Medical Genetics database providing standardized condition identifiers. Primary coding system for conditions.

**OMIM** (Online Mendelian Inheritance in Man)
:   Comprehensive database of genetic disorders. Used for condition cross-references.

**MONDO** (Monarch Disease Ontology)
:   Unified disease ontology providing standardized condition identifiers.

**HPO** (Human Phenotype Ontology)
:   Standardized phenotype terms used for conditions and mode of inheritance.

**Orphanet**
:   Database of rare diseases. Used for condition cross-references.

**HGNC** (HUGO Gene Nomenclature Committee)
:   Official gene nomenclature database. Gene symbols and identifiers appear in gene context qualifiers.

**dbSNP**
:   NCBI SNP database. External cross-reference source for variants.

**identifiers.org**
:   Standardized URL namespace for biomedical identifiers used in mapping IRIs.
