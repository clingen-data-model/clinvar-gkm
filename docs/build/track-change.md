# Track Change Over Time

A bundle is the state of ClinVar at one release. To follow how a variant's classification, or a submitter's
submissions, changed from week to week, combine the releases into a **history table**: one row for each version
of each statement, with the releases it was current for. This page builds that table from a monthly full and the
weekly deltas, queries it, and shows the cheaper alternative when two points in time are enough: comparing two
monthlies. From the 1.3 line, each bundle's `changeEvent` section already lists the version bumps and changes of the
line, without building anything ([Use the change events](#use-the-change-events)).

!!! note "Prerequisites"
    - **Python 3.9 or later** (tested with 3.14.5) and the **`duckdb`** Python package (tested with 1.5.4):

        ```bash
        curl -fsSO https://clinvar-gkm.org/1.3/assets/scripts/track-history.py
        python3 -m venv .venv
        . .venv/bin/activate
        pip install duckdb==1.5.4
        ```

      The later blocks run `python3` in this virtual environment, from the same working directory.
    - **Data.** A history from deltas only downloads every delta since 2026-07-06 and its manifest: 22 deltas,
      0.55 GB, and 0.26 GB of manifests. A complete history adds one monthly full, 4.5 GB, read once after its
      sha256 is checked. Comparing two monthlies reads two of them. See [Scope](#scope) for what each gives.
    - **Disk and time.** The deltas-only history is a DuckDB file of 0.12 GB, built in about 4 minutes after
      the download. A history from a monthly also holds a row for each of the monthly's statements (about 28
      million), so expect a few GB.

---

## Scope { #scope }

- **History on the host starts at 2026-06-27.** The first monthly is the frozen 1.1 line's `2026-07`, built from
  the 2026-06-27 release, and the first delta is 2026-07-06. The same weeks are in the frozen 1.0 line, in
  schema 1.0.1; this page uses the newest line that holds each week.
- **It spans two schemas.** Releases up to 2026-10-31 are in `v1/1.1/` (schema 1.1.0); from 2026-10-31 on, in
  `v1/1.3/` (schema 1.3.0). The frozen `v1/1.2/` line (schema 1.2.0) holds 2026-10-31 to 2026-11-22 too, but
  `update` takes each week from the newest line that holds it, so the history reads no 1.2 bundle. The 1.3 line
  starts from a checkpoint monthly at 2026-10-31, and its first delta, 2026-11-08, is computed against that
  checkpoint, so it carries ClinVar's changes only. A record that didn't change keeps, in the history, the form it
  had in the last 1.1 delta that carried it. The history keeps only values whose path and meaning are the same in
  both schemas (below): every row of the deltas-only history still current at 2026-11-29, 2,646,820 of them from
  1.1 deltas, has the classification, review status and submitter of the same key in the 2026-11-29 release. For
  any other value, compare the two `2026-11` monthlies, `v1/1.1/clinvar-gkm_2026-11.json.gz` and
  `v1/1.3/clinvar-gkm_2026-11.json.gz`: both are the 2026-10-31 release, so every difference between them comes
  from the schema (and the 1.3.0 recodes, below), not from ClinVar.
- **The 1.3 line changes some codings, not ClinVar's labels.** From 1.3.0, the somatic clinical impact tiers,
  the VUS sub-tiers and `pathogenic/likely pathogenic` are coded as their guidelines code them
  ([Known Issues](../reference/known-issues.md#guideline-codings-before-1-3-0)). The history keeps ClinVar's
  label (`classification.name`), which is the same in every line, so it is unaffected. Code that reads the
  codings across the lines can recode the older bundles with `recode-1-3-0.py` first.
- **Release dates come from the bundle, or from `index.json`.** From 1.3.0 a bundle names its release in its
  root (`release`; [Bundle Root](../output-reference/overview.md#bundle-root)), and `track-history.py` reads it
  there: `base` takes a 1.3 full's release from its root and refuses a delta, and `update` checks each 1.3 delta's
  root against its manifest and the chain. A bundle before 1.3.0 carries no release date, so the script finds it in `index.json` by the file's
  sha256. A row's `valid_from` is the `release` of the delta that added it, or the monthly's `source_release` for
  rows loaded from the monthly (current then, and possibly earlier). The dates inside records, such as an SCV's
  `submitted` contribution date or, from 1.3.0, a VCV's `updated` date, are ClinVar's dates, not release dates.
- **Crossing into the 1.3 line keeps the older codings of recoded records.** The 1.3 line starts at the same
  checkpoint as 1.2 (monthly `2026-11`, the 2026-10-31 release, rebuilt with the 1.3.0 recodes), so a record changed
  only by the recode is in no 1.3 delta. A history built from the 1.1 deltas keeps such a record's 1.1 coding until
  ClinVar changes it. The history's columns are ClinVar's labels, which the recode doesn't change; for the codings,
  start from the 1.3 checkpoint monthly, or recode the older bundles with `recode-1-3-0.py`
  ([Known Issues](../reference/known-issues.md#guideline-codings-before-1-3-0)).
- **Use the 1.3 version of the script.** A copy of `track-history.py` from the 1.2 docs stops on the root fields
  of a 1.3 bundle, and `update` reads every line's deltas, so an older copy stops at the first 1.3 delta. Download
  it again from the 1.3 docs; it reads the older lines' bundles too.
- **A history from deltas only** sees every change from 2026-07-06 on, but not the state before a statement's
  first change: a statement that never changed has no row, and a statement's first row is its first new
  version. Start from a monthly to have both.

---

## Build the history { #build-the-history }

[`track-history.py`](../assets/scripts/track-history.py) builds the table in `clinvar-gkm-history.duckdb`:

| Column | Description |
| --- | --- |
| `section` | `scv`, `vcv` or `rcv` |
| `stable_id` | The key without ClinVar's version: the SCV accession (`SCV000024262`, the record's `clinvarScvId`), or the VCV or RCV accession with its group and type suffix (`VCV000183114-G-PATH`, `RCV000041109-G-PATH-CP`). The rows of one statement across versions share it |
| `key` | The bundle key, with the version (`clinvar.submission:SCV000024262.158`, `VCV000183114.35-G-PATH`) |
| `proposition` | The statement's proposition key. Proposition keys carry no version (`SCV000024262-PATH`, `VCV000183114-G-PATH`) |
| `classification` | `classification.name` |
| `review_status` | The `clinvarScvReviewStatus` (SCV) or `clinvarReviewStatus` (VCV, RCV) extension |
| `submitter` | An SCV's submitter: the `contributor` of its `submitted` contribution (`clinvar.submitter:3`) |
| `valid_from` | The release the row became current |
| `valid_to` | The release whose delta deleted or replaced it; NULL while it is current |

It is a slowly changing dimension of type 2. For each delta, in release order, the script adds a row for every
SCV, VCV and RCV record of the delta bundle, and closes the current row of every key the delta deletes (the
manifest's `deleted` lists) or replaces. A new ClinVar version arrives as a delete of the old key and an add of the
new one ([Weekly Deltas](../data-access/weekly-deltas.md#manifestjson)), so it closes one row and opens the next
under the same `stable_id`. It checks the chain (each delta's `baseline_release` is the release before it) and
each download's sha256, and takes every path from the `index.json` files.

### A complete history, from the first monthly { #from-a-monthly }

```bash
MONTHLY=$(curl -fsS https://data.clinvar-gkm.org/v1/1.1/index.json | python3 -c '
import json, sys
print(next(m["path"] for m in json.load(sys.stdin)["datasets"]["monthly"] if m["release"] == "2026-07"))')
curl -fO "https://data.clinvar-gkm.org/${MONTHLY}"
python3 track-history.py base clinvar-gkm_2026-07.json.gz --line v1/1.1
python3 track-history.py update
```

`base` finds the monthly in the line's `index.json` by its sha256 and loads its statements as current at its
`source_release` (2026-06-27). This was not run for this page; reading a monthly's statements (about 28
million) is estimated at about 10 minutes, from the measured 12.5 s for the 0.9 million statements of the
2026-11-08 delta.

### A history from deltas only { #from-deltas-only }

```bash
python3 track-history.py base --from-release 2026-06-27
python3 track-history.py update
```

```text
history starts at 2026-06-27 (deltas only, from 2026-06-27)
2026-07-06 (v1/1.1): 5535 statement rows added
2026-07-15 (v1/1.1): 11593 statement rows added
…
2026-10-31 (v1/1.1): 171431 statement rows added
2026-11-08 (v1/1.3): 924737 statement rows added
2026-11-15 (v1/1.3): 23061 statement rows added
2026-11-22 (v1/1.3): 14603 statement rows added
2026-11-29 (v1/1.3): 2701 statement rows added
history at 2026-11-29
```

Run `update` again after each weekly release to add the new deltas. `update --to 2026-10-31` stops at a release.

---

## Query the history { #query-the-history }

The queries run in DuckDB on `clinvar-gkm-history.duckdb`. Each block is a complete Python script; the output
shown is from the deltas-only history at 2026-11-15.

### One variant's classification timeline { #one-variants-classification-timeline }

The germline pathogenicity classification ClinVar shows for a variant is its VCV aggregate statement, the
`-G-PATH` key ([VCV Statements](../output-reference/vcv-statements.md)). Its rows, oldest first:

```bash
python3 - <<'EOF'
import duckdb
con = duckdb.connect("clinvar-gkm-history.duckdb", read_only=True)
con.sql("""
  SELECT key, classification, review_status, valid_from, valid_to
  FROM history WHERE stable_id = 'VCV000487338-G-PATH'
  ORDER BY valid_from
""").show(max_width=200)
EOF
```

```text
┌────────────────────────┬──────────────────────────────┬──────────────────────────────────────────────────────┬────────────┬────────────┐
│          key           │        classification        │                    review_status                     │ valid_from │  valid_to  │
│        varchar         │           varchar            │                       varchar                        │  varchar   │  varchar   │
├────────────────────────┼──────────────────────────────┼──────────────────────────────────────────────────────┼────────────┼────────────┤
│ VCV000487338.20-G-PATH │ Pathogenic                   │ criteria provided, multiple submitters, no conflicts │ 2026-09-05 │ 2026-09-13 │
│ VCV000487338.21-G-PATH │ Pathogenic/Likely pathogenic │ criteria provided, multiple submitters, no conflicts │ 2026-09-13 │ 2026-09-23 │
│ VCV000487338.22-G-PATH │ Pathogenic/Likely pathogenic │ criteria provided, multiple submitters, no conflicts │ 2026-09-23 │ 2026-09-28 │
│ VCV000487338.22-G-PATH │ Pathogenic                   │ criteria provided, multiple submitters, no conflicts │ 2026-09-28 │ 2026-10-18 │
│ VCV000487338.23-G-PATH │ Likely pathogenic            │ reviewed by expert panel                             │ 2026-10-18 │ NULL       │
└────────────────────────┴──────────────────────────────┴──────────────────────────────────────────────────────┴────────────┴────────────┘
```

A new version is a new key; a change without a new version (2026-09-28) is a new row under the same key. The
VCV accession's number is the variant's ClinVar variation ID: the proposition `VCV000487338-G-PATH` is about
`clinvar:487338`. For the statements at other levels of the hierarchy (`-G-PATH-CP`, `-G-PATH-EP`, …), use their
`stable_id`.

### SCV reclassifications by submitter { #scv-reclassifications-by-submitter }

A reclassification is two consecutive rows of one SCV whose classifications differ: usually the delete of one
version and the add of the next. Counted by submitter, with the submitters' names from the published
`submitter` table (a 0.1 MB file):

```bash
curl -fO https://data.clinvar-gkm.org/v1/1.3/parquet/submitter.parquet
python3 - <<'EOF'
import duckdb
con = duckdb.connect("clinvar-gkm-history.duckdb", read_only=True)
con.sql("""
  CREATE TEMP VIEW scv_changes AS
  WITH s AS (
    SELECT *, lag(classification) OVER w AS before, lag(valid_to) OVER w AS before_to
    FROM history WHERE section = 'scv'
    WINDOW w AS (PARTITION BY stable_id ORDER BY valid_from, key))
  SELECT stable_id, valid_from AS release, before, classification AS after, submitter
  FROM s WHERE before_to = valid_from AND after IS DISTINCT FROM before
""")
con.sql("""
  SELECT c.submitter, s.name, count(*) AS changes, count(DISTINCT stable_id) AS scvs
  FROM scv_changes c
  LEFT JOIN 'submitter.parquet' s ON s.id = c.submitter
  GROUP BY ALL ORDER BY changes DESC LIMIT 4
""").show(max_width=200)
EOF
```

```text
┌──────────────────────────┬───────────────────────────────────────────┬─────────┬───────┐
│        submitter         │                   name                    │ changes │ scvs  │
│         varchar          │                  varchar                  │  int64  │ int64 │
├──────────────────────────┼───────────────────────────────────────────┼─────────┼───────┤
│ clinvar.submitter:505870 │ CeGaT Center for Human Genetics Tuebingen │     628 │   628 │
│ clinvar.submitter:3      │ OMIM                                      │     319 │    42 │
│ clinvar.submitter:26957  │ GeneDx                                    │      38 │    38 │
│ clinvar.submitter:61756  │ Ambry Genetics                            │      37 │    37 │
└──────────────────────────┴───────────────────────────────────────────┴─────────┴───────┘
```

Read the counts with the records in hand. 284 of OMIM's 319 changes are between `Pathogenic` and `Affects` on
the same 42 SCVs, which take a new version almost every week: `SCV000024286` alternates between the two in its
versions 137 to 156. To see one SCV's versions, select its rows: `WHERE stable_id = 'SCV000024286'`.

### Conflicts appearing and resolving { #conflicts-appearing-and-resolving }

A VCV aggregate whose classification becomes, or stops being, `Conflicting classifications of pathogenicity`,
per release:

```bash
python3 - <<'EOF'
import duckdb
con = duckdb.connect("clinvar-gkm-history.duckdb", read_only=True)
con.sql("""
  WITH s AS (
    SELECT *, lag(classification) OVER w AS before, lag(valid_to) OVER w AS before_to
    FROM history WHERE section = 'vcv' AND stable_id LIKE '%-G-PATH'
    WINDOW w AS (PARTITION BY stable_id ORDER BY valid_from, key))
  SELECT valid_from AS release,
         count(*) FILTER (WHERE classification = 'Conflicting classifications of pathogenicity') AS appeared,
         count(*) FILTER (WHERE before = 'Conflicting classifications of pathogenicity') AS resolved
  FROM s WHERE before_to = valid_from AND classification IS DISTINCT FROM before
  GROUP BY 1 ORDER BY 1 DESC LIMIT 5
""").show()
EOF
```

```text
┌────────────┬──────────┬──────────┐
│  release   │ appeared │ resolved │
│  varchar   │  int64   │  int64   │
├────────────┼──────────┼──────────┤
│ 2026-11-15 │       18 │        6 │
│ 2026-11-08 │      124 │       36 │
│ 2026-10-31 │      184 │       47 │
│ 2026-10-24 │        9 │        1 │
│ 2026-10-18 │       64 │       66 │
└────────────┴──────────┴──────────┘
```

From deltas only, a conflict is counted when the VCV's earlier version is in the history too; a history from a
monthly counts every one.

---

## Use the change events { #use-the-change-events }

From 1.3.0 every bundle has a `changeEvent` section ([Change Events](../output-reference/change-events.md)): one
record for each `scv`, `vcv` and `rcv` record a release added, updated, deleted or gave a new ClinVar version, with
the old and the new key of each new version. A full bundle holds the events of its whole line since the line's
checkpoint, so the published `changeEvent.parquet` is this page's history without the classifications, for the
current line.

Use it in place of matching keys without their version:

| Question | History table (above) | `changeEvent` |
| --- | --- | --- |
| Which statements got a new version this week? | rows whose `valid_from` is the release and whose `stable_id` had an earlier row | `event = 'versioned'` and `release` = the release |
| What did a statement's key used to be? | the previous row of its `stable_id` | `previous_key` |
| Did the content change without a new version? | a new row under the same `key` | `event = 'updated'` |
| What was the classification before? | the previous row's `classification` | not carried: look `previous_key` up in the earlier release's table, or keep the history table |

The first two, on the published table (download `changeEvent.parquet` from
[Parquet Files](../data-access/parquet.md#download); DuckDB as in the Prerequisites above):

```bash
python3 - <<'EOF'
import duckdb
duckdb.sql("""
  SELECT release, section, count(*) AS versioned
  FROM 'changeEvent.parquet' WHERE event = 'versioned'
  GROUP BY ALL ORDER BY release DESC, section
""").show()
duckdb.sql("""
  SELECT release, event, previous_key, key
  FROM 'changeEvent.parquet' WHERE stable_id = 'VCV000487338-G-PATH'
  ORDER BY release
""").show(max_width=200)
EOF
```

The `stable_id` of a change event is the history table's: the same rule, so the two join on `(section, stable_id)`.
The change events start at the line's checkpoint; the history table spans lines (see [Scope](#scope)).

---

## Compare two releases { #compare-two-releases }

When two points in time are enough, skip the history: extract the statements of two monthlies and join them on
`stable_id`. `extract` writes one release's statements, with the same columns as the history less the two dates,
to a Parquet file. The 1.1 line's first and last monthlies, 2026-06-27 and 2026-10-31:

```bash
for MONTH in 2026-07 2026-11; do
  P=$(curl -fsS https://data.clinvar-gkm.org/v1/1.1/index.json | python3 -c "
import json, sys
print(next(m['path'] for m in json.load(sys.stdin)['datasets']['monthly'] if m['release'] == '${MONTH}'))")
  curl -fO "https://data.clinvar-gkm.org/${P}"
  python3 track-history.py extract "clinvar-gkm_${MONTH}.json.gz" "statements-${MONTH}.parquet"
done
```

```bash
python3 - <<'EOF'
import duckdb
duckdb.sql("""
  SELECT stable_id, a.classification AS before, b.classification AS after
  FROM 'statements-2026-07.parquet' a JOIN 'statements-2026-11.parquet' b USING (section, stable_id)
  WHERE section = 'vcv' AND stable_id LIKE '%-G-PATH' AND a.classification IS DISTINCT FROM b.classification
  ORDER BY stable_id LIMIT 10
""").show()
EOF
```

A `FULL JOIN` adds the statements present in only one release (new variants, and withdrawn ones). Each monthly
is a 4.5 GB download read once; the extraction is estimated at about 10 minutes per monthly (see
[A complete history](#from-a-monthly)). Two monthlies of the same line compare only ClinVar's changes; a monthly
of `v1/1.1` and one of `v1/1.3` compare schemas too ([Scope](#scope)).

!!! info "How these recipes were tested"
    - On 2026-12-03, the deltas-only history was built from the 22 published deltas from 2026-07-06 to 2026-11-29
      (18 from the 1.1 line, then 4 from the 1.3 line) with the 1.3 copy of `track-history.py`, in 14 minutes on an
      Apple M2 Pro laptop, the downloads of the 1.1 deltas and of every manifest included. The output shown under
      [A history from deltas only](#from-deltas-only) is that run's.
    - The queries were run on a history built the same way with `update --to 2026-11-15`; the output shown is that
      run's, and is the same as these queries gave on the 1.1 and 1.2 deltas before the 1.3 line. On the history at
      2026-11-29, OMIM has 391 changes, and the conflicts query adds 2026-11-22 (21 appeared, 20 resolved) and
      2026-11-29 (3, 8).
    - Every row of the history still current at 2026-11-29 (3,607,823 rows) was compared with the `scv`, `vcv` and
      `rcv` tables of the published 2026-11-29 Parquet, which are built from that release's full bundle: each key
      is in them, with the same classification, review status and submitter.
    - `extract` and the comparison query were run on two 1.3 deltas, 2026-11-08 and 2026-11-29, in place of the
      two monthlies (8 rows).
