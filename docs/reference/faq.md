# FAQ

Answers to recurring questions. [New to ClinVar-GKM](#new-to-clinvar-gkm) answers the first questions about the
files; the sections after it explain how ClinVar content appears in ClinVar-GKM, where the behavior comes from in
the pipeline and how to see it in the data.

---

## New to ClinVar-GKM { #new-to-clinvar-gkm }

### Which release is this file? { #which-release-is-this-file }

From 1.3.0 the file says: its first lines give its `release`, `line` and `kind` (`full` or `delta`), and a delta's
`baseline_release` ([Bundle Root](../output-reference/overview.md#bundle-root)). A monthly's `release` is the
weekly release it was built from, its `source_release`, not its month: `clinvar-gkm_2026-12` says
`"release": "2026-11-29"`. To read them from a bundle you have downloaded, without decompressing all of it:

```bash
gunzip -c clinvar-gkm_00-latest.json.gz | head -6
```

A bundle before 1.3.0 carries its `schema_version` but no release date, so the file name says. A weekly full or a
delta is named for its release (`clinvar-gkm-delta_2026-1115` is the 2026-11-15 release). A monthly is named for
ClinVar's monthly it lines up with, and is built from the last weekly release before it, its `source_release`:
`clinvar-gkm_2026-11` is the 2026-10-31 release. A `00-latest` copy is named for neither; find its sha256 in the
line's `index.json` to get its entry. Record the release when you download such a file. See
[How Releases Work](../data-access/release-model.md) and
[How a delta updates a copy](../data-access/keep-current.md#how-a-delta-updates-a-copy).

### Why did a record show as deleted and added? { #why-did-a-record-show-as-deleted-and-added }

Because ClinVar gave it a new version. SCV, VCV and RCV keys carry the accession's version, so a new version is
a new key: the delta's manifest deletes the old key and the delta bundle adds the new one
(`clinvar.submission:SCV000024262.157` → `.158` in the 2026-11-15 delta). Nothing was lost. To follow one
accession, match it without its version, as the history table in
[Track Change Over Time](../build/track-change.md) does. From 1.3.0 the delta's `changeEvent` section pairs the two
keys as one `versioned` event ([Change Events](../output-reference/change-events.md)). See also
[Weekly Deltas](../data-access/weekly-deltas.md#manifestjson).

### Why does a script stop on a 1.3 bundle? { #why-does-a-script-stop-on-a-13-bundle }

A 1.3 bundle has [root fields](../output-reference/overview.md#bundle-root) (`release`, `line`, `kind`, and on a
delta `baseline_release`) on their own lines after `schema_version`. The copies of `keep-current.py`,
`track-history.py` and `replay-bundle.py` from the 1.2 docs expect a section on the third line, so they stop on a
1.3 bundle. Download the 1.3 versions from the 1.3 docs; they read 1.2 and older bundles too. A program of your
own that reads the bundle line by line should accept a root line `  "<name>": "<text>",` and ignore one it
doesn't know. A JSON parser reading the whole file needs no change.

### Can I apply 1.2 deltas to 1.1 data? { #can-i-apply-12-deltas-to-11-data }

No. Each version line holds bundles of one schema, and its deltas apply only to its own records. The 1.2 line's
first delta builds on 2026-10-31, the last release of the 1.1 line, so the dates line up, but applying it to 1.1
data would mix 1.1.0 and 1.2.0 records. The same holds for 1.3 deltas and 1.2 data: both lines start at the
2026-10-31 checkpoint and both have deltas for 2026-11-08 to 2026-11-22. Check that a delta's `schema_version` equals your copy's, and when the
line changes, start again from the new line's first monthly. See
[Line changes](../data-access/keep-current.md#line-changes) and
[Versioning & Releases](versioning.md).

### How big is it, and do I need the full bundle? { #how-big-is-it }

| File | Size |
| --- | --- |
| A full bundle (monthly or weekly) | 4.9 GB compressed, 68.5 GB of JSON, about 92 million records |
| The published Parquet | One table per bundle section, 4.6 GB in all; download only the tables you need |
| A weekly delta | 5 to 60 MB |

You rarely need a full bundle. To query, use the Parquet tables. To stay current, apply the weekly deltas to a
copy ([Keep Your Data Current](../data-access/keep-current.md)). A full bundle is for a complete JSON copy or for
building your own tables, and is read as a stream, never loaded whole into memory. See
[Choose Your Data](../start/choose-your-data.md).

---

## Where does an SCV proposition's gene context come from?

The gene in an SCV proposition's `geneContextQualifier` always comes from the **variant**, never from the
submitter. The submitter's own gene symbols are kept alongside it, in the `submittedGeneSymbols` extension. From
1.1.0, a `geneContextSource` extension says where the gene came from.

### How the qualifier is built

Step 2 of `gkm_scv_statement_proc` (see [Propositions](../pipeline/scv-statements/propositions.md)) builds the
qualifier as follows:

- **The gene** is the variant's single representative gene, taken from the upstream `single_gene_variation`
  table (built by `clinvar-ingest-bq-tools`). That table picks at most one gene per variant by rules applied in
  order, strongest evidence first: the gene named in the variant's own name (a MANE transcript, an HGVS-style
  name or a star allele), then ClinVar's gene associations, then the shared gene of a haplotype's or genotype's
  alleles. Several rules are calculated upstream rather than supplied by ClinVar. See the
  [Single Gene Variation method](https://github.com/clingen-data-model/clinvar-ingest-bq-tools/blob/main/docs/methods/single-gene-variation.md) for the rules, the reasons for them and their known limitations.
- **The gene sets** the qualifier's `name` (the gene symbol), its `primaryCoding` (the NCBI Gene id) and its
  HGNC `mappings`. The symbol and HGNC id are the ones the upstream method used for that release, so they come
  with the gene, even for a gene ClinVar names in the variant title without associating it.
- **The submitter's genes** are the symbols the submitter gave in their submitted variant record. They are
  attached to the qualifier as the `submittedGeneSymbols` extension, verbatim and in submitted order. They never
  choose the gene.
- **The source** is the `geneContextSource` extension, on every qualifier from 1.1.0:
    - `submittedSymbolMatches`: the submitter's symbols include the qualifier's symbol
    - `submittedSymbolDiffers`: the submitter gave symbols, but none equals the qualifier's symbol
    - `inferredFromVariant`: the submitter gave no symbols
    - `submittedNotNormalized`: the placeholder (next item)

  Symbols are compared after trimming spaces and ignoring case, so `C19ORF12` matches `C19orf12`. The schema
  accepts only these four values.
- **The placeholder** applies when the variant has no single representative gene but the submitter named one.
  From 1.1.0, the qualifier's `name` is the submitter's symbol, verbatim; several symbols are joined with
  `, ` in submitted order. It has no `primaryCoding`, the submitter's symbols are in `submittedGeneSymbols`, and
  `geneContextSource` is `submittedNotNormalized`. The 1.0.1 releases name it with the literal text
  `submitted genes were not normalized`.
- **When neither source has a gene**, the proposition has no `geneContextQualifier`.

VCV and RCV propositions carry no gene context qualifier.

For example, `SCV000024718-PATH` has a qualifier gene of `GBA1` (NCBI Gene `2629`), while the submitter
wrote `GBA`, the gene's previous symbol. The symbols differ, but the gene is the same:

```json
"geneContextQualifier": {
  "type": "MappableConcept",
  "conceptType": "gene",
  "name": "GBA1",
  "primaryCoding": {
    "code": "2629",
    "name": "GBA1",
    "system": "https://www.ncbi.nlm.nih.gov/gene/",
    "iris": ["https://identifiers.org/ncbigene:2629", "https://www.ncbi.nlm.nih.gov/gene/2629"]
  },
  "mappings": [
    {
      "coding": {
        "code": "4177",
        "system": "https://www.genenames.org",
        "iris": ["https://identifiers.org/hgnc:4177", "https://www.genenames.org/data/gene-symbol-report/#!/hgnc_id/4177"]
      },
      "relation": "exactMatch"
    }
  ],
  "extensions": [
    { "name": "submittedGeneSymbols", "value": ["GBA"] },
    { "name": "geneContextSource", "value": "submittedSymbolDiffers" }
  ]
}
```

### How the two sources compare

Across the 6.74 million SCV propositions in the 1.0.1 2026-10 monthly (built from the 2026-09-28 release and
frozen under `v1/1.0/`), the last release before `geneContextSource`, with symbols compared exactly:

| Case | Propositions | Share |
| --- | --- | --- |
| The submitter's gene is the qualifier gene | 5,781,673 | 85.8% |
| The submitter gave the qualifier gene plus others | 101 | <0.1% |
| The submitter's gene differs from the qualifier gene | 27,817 | 0.4% |
| The gene is inferred from the variant; the submitter gave none | 881,325 | 13.1% |
| Placeholder: the submitter gave a gene, the variant has no single gene | 4,814 | 0.1% |
| No gene from either source | 40,849 | 0.6% |

The 27,817 differing cases break down as follows:

| Kind of difference | Propositions | Example |
| --- | --- | --- |
| The submitted symbol is not a gene symbol in the release's gene list — mostly a previous symbol of the same gene (`GBA` → `GBA1`, `MUT` → `MMUT`, `C10orf2` → `TWNK`, `IKBKAP` → `ELP1`) | 24,545 | `SCV000024718-PATH` |
| The submitted gene is another gene ClinVar associates with the variant | 2,541 | `SCV000425435-PATH`: `ITGA4` vs submitted `CERKL` |
| The submitted gene is a gene ClinVar does not associate with the variant | 731 | `SCV004053541-PATH`: `PRAMEF18` vs submitted `PRAMEF22` |

The two sources therefore agree almost everywhere. In the 1.0.1 releases (frozen under `v1/1.0/`), three gaps
remained:

- **Inferred genes were not marked.** For 881,325 propositions the qualifier states a gene the submitter never
  stated, and nothing in the record distinguished an inferred gene from a submitted one. You had to compare
  `name` with `submittedGeneSymbols`: when the extension is absent, the gene is inferred.
- **Placeholder names were not genes.** For the 4,814 placeholder propositions, the submitter's gene was only
  in `submittedGeneSymbols`. Grouping or filtering on the qualifier `name` treated `submitted genes were not
  normalized` as if it were a gene.
- **A differing symbol is usually a renamed gene.** Matching the submitter's symbol to the qualifier's symbol
  by string comparison over-reports disagreement. Only the last two rows of the table above are different
  genes.

From 1.1.0, the first two gaps are closed and the third is labeled:

- Inferred genes are marked `geneContextSource` = `inferredFromVariant`.
- Placeholder names carry the submitter's symbol and are marked `submittedNotNormalized`. A placeholder is still
  not a normalized gene, so filter on `primaryCoding` (in the Parquet, `geneContextQualifier.primaryCoding`) when
  you need one.
  Filtering on `name` alone now also matches placeholders: 29 `TP53` placeholders in 2026-10-18, for example.
- `submittedSymbolDiffers` says only that the symbols differ, not that the genes do. With the case-insensitive
  comparison it covers 28,507 propositions in 2026-10-18, where an exact comparison finds 28,653. The other 146
  differ only by case and are now `submittedSymbolMatches`.

### How to see it in the data

The qualifier is part of each SCV proposition in the bundle, and the `geneContextQualifier` STRUCT column of the
proposition Parquet tables. The query below runs in [DuckDB](https://duckdb.org/docs/installation/) (tested with
1.5.4) from the folder that holds `propositionPathogenicity.parquet`, downloaded from
[Parquet Files](../data-access/parquet.md#download), which lists the prerequisites:

```sql
-- Extensions are picked by name: the qualifier can carry two.
SELECT id,
       geneContextQualifier.name               AS qualifier_gene,
       geneContextQualifier.primaryCoding.code AS ncbi_gene,
       [e.value_string_array FOR e IN geneContextQualifier.extensions
                             IF e.name = 'submittedGeneSymbols'][1] AS submitted_gene_symbols,
       [e.value_string FOR e IN geneContextQualifier.extensions
                       IF e.name = 'geneContextSource'][1]          AS gene_context_source
FROM 'propositionPathogenicity.parquet'
WHERE id IN ('SCV001494816-PATH', 'SCV000024718-PATH', 'SCV005419060-PATH', 'SCV000039919-PATH');
```

With the 2026-10-31 release:

```text
id                 qualifier_gene  ncbi_gene  submitted_gene_symbols  gene_context_source
SCV000024718-PATH  GBA1            2629       [GBA]                   submittedSymbolDiffers
SCV000039919-PATH  SERPINC1        462        NULL                    inferredFromVariant
SCV001494816-PATH  KCNT1           NULL       [KCNT1]                 submittedNotNormalized
SCV005419060-PATH  TTN             7273       [TTN, TTN-AS1]          submittedSymbolMatches
```

In the 1.0.1 releases (frozen under `v1/1.0/`), `SCV001494816-PATH` is named `submitted genes were not
normalized` and has no `geneContextSource`.

The 1.1 Parquet tables flattened the qualifier into `gene_context_id` (the qualifier's `ncbigene:` id, NULL for
the placeholder), `submitted_gene_symbols` and `gene_context_source` columns. The 2.0 tables keep it whole, as
above; [Qualifiers are STRUCTs](../parquet/migrating-from-1.1.md#qualifiers-are-structs) gives the expression for
each 1.1 column.

### Gene context is not the variant's gene list

The qualifier holds one representative gene. A variant's full set of ClinVar gene associations — every gene it
lies in, overlaps or is near, each with a relationship type — is a different relationship. It is carried on the
variant as the `clinvarGeneList` extension (see [GeneListItem](../output-reference/classes/GeneListItem.md)).
Use the gene list to find all variants touching a gene, and the gene context qualifier for the gene a
classification is framed around.
