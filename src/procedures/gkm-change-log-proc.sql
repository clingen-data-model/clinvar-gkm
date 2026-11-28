-- ============================================================================
-- gkm_change_log — per-release A/U/D change log for the gkm_* record tables
-- ============================================================================
-- For each tracked gkm_* table, records which records were Added / Updated /
-- Deleted vs the prior release, into a single per-release meta table
-- <S>.gkm_change_log:
--
--   table_name        STRING   -- e.g. 'gkm_scv_statement'
--   change_type       STRING   -- 'A' (added) | 'U' (updated) | 'D' (deleted)
--   pk                STRING   -- the record's primary-key value
--   baseline_release  DATE     -- release the diff was computed against (NULL on first run)
--   compare_release   DATE     -- this release
--
-- This log is the driver for incremental GKS carry-forward: a record whose pk is
-- NOT in the log for its table is unchanged (carry forward from the prior release);
-- A/U get recomputed, D get deleted.
--
-- Every tracked gkm_* table has a single-value primary key (verified): 'id' for the
-- final artifacts / dict tables. `gkm_catvar` / `gkm_dict_variation` may contain
-- exact-duplicate id rows (a separate catvar-proc data issue), so each table is
-- de-duplicated to one canonical content per pk (GROUP BY pk + MIN) before
-- diffing — the dup collapses harmlessly.
--
-- Comparison is two-tier for speed + order-independence: cheap raw TO_JSON_STRING
-- compare, then `canonicalize_json` only on rows whose bytes differ (so unordered
-- ARRAY_AGG / array order does not create false 'U's).
--
-- Baseline = nearest existing prior release (schema_on(prev_release_date)).
-- FIRST RUN / no baseline table for a tracked table: every current record is 'A'.
--
-- To track more tables, add {name, pk, row_filter} to the `tracked` array. `pk` is any valid
-- SQL expression over the table's columns (e.g. a nested field like `in`.variation_id).
-- `row_filter` (NULL = every row) is a predicate over the table's columns, applied to the
-- current AND the baseline table, so the log sees exactly the rows the export writes (1.3.0, P2).
-- gkm_dict_condition_set uses export-gkm-dicts.sh's `ARRAY_LENGTH(concepts) > 1`: a set that
-- shrinks to one member is then a delete, not an update the export would drop. Keep the two
-- (and oracle-delta-reconstruction.sh's row_filter) the same.
-- ============================================================================

CREATE OR REPLACE PROCEDURE `clinvar_ingest.gkm_change_log`(on_date DATE)
BEGIN
  DECLARE tracked ARRAY<STRUCT<name STRING, pk STRING, row_filter STRING>> DEFAULT [
    -- catvar outputs (Plan 1). NOTE: the gkm_json JSON-render outputs (gkm_catvar,
    -- gkm_scv_statement, gkm_rcv_statement, gkm_vcv_statement) were REMOVED in Plan 4 —
    -- gkm_json_proc is retired from the hot path, so those tables are no longer built and
    -- must not be diffed here (missing-table analysis error). The published product is the
    -- gkm_dict_* set below.
    STRUCT('gkm_dict_variation'        AS name, 'id' AS pk, CAST(NULL AS STRING) AS row_filter),
    STRUCT('gkm_dict_sequence_reference',     'key', NULL),
    STRUCT('gkm_dict_location',               'key', NULL),
    STRUCT('gkm_dict_allele',                 'key', NULL),
    STRUCT('gkm_dict_copy_number_count',      'key', NULL),
    STRUCT('gkm_dict_copy_number_change',     'key', NULL),
    STRUCT('gkm_dict_gene',                   'key', NULL),
    -- scv condition/statement outputs (Plan 2)
    STRUCT('gkm_dict_condition',              'id', NULL),
    STRUCT('gkm_dict_condition_set',          'id', 'ARRAY_LENGTH(concepts) > 1'),
    STRUCT('gkm_dict_therapy',                'key', NULL),
    STRUCT('gkm_dict_therapygroup',           'key', NULL),
    STRUCT('gkm_scv_condition_sets',          'scv_id', NULL),
    STRUCT('gkm_dict_submitter',              'key', NULL),
    STRUCT('gkm_dict_proposition',            'key', NULL),
    STRUCT('gkm_dict_evidence_line',          'id', NULL),
    STRUCT('gkm_dict_scv',                    'id', NULL),
    -- rcv/vcv statement outputs (Plan 3). The 3 per-side `_agg` intermediates are
    -- deliberately NOT tracked — they feed these dict/proposition/evidence_line outputs.
    STRUCT('gkm_dict_rcv',                    'id', NULL),
    STRUCT('gkm_dict_rcv_proposition',        'key', NULL),
    STRUCT('gkm_dict_rcv_evidence_line',      'id', NULL),
    STRUCT('gkm_dict_vcv',                    'id', NULL),
    STRUCT('gkm_dict_vcv_proposition',        'key', NULL),
    STRUCT('gkm_dict_vcv_evidence_line',      'id', NULL)
  ];
  DECLARE i INT64 DEFAULT 0;
  DECLARE t STRUCT<name STRING, pk STRING, row_filter STRING>;
  DECLARE base_schema STRING;
  DECLARE base_rel DATE;
  DECLARE cur_rel DATE;
  DECLARE base_has BOOL;
  DECLARE q STRING;

  FOR rec IN (SELECT s.schema_name FROM `clinvar_ingest.schema_on`(on_date) AS s)
  DO
    SET base_schema = (SELECT schema_name FROM `clinvar_ingest.schema_on`(
                        (SELECT prev_release_date FROM `clinvar_ingest.schema_on`(on_date))));
    SET base_rel = (SELECT release_date FROM `clinvar_ingest.schema_on`(
                      (SELECT prev_release_date FROM `clinvar_ingest.schema_on`(on_date))));
    SET cur_rel = (SELECT release_date FROM `clinvar_ingest.schema_on`(on_date));

    EXECUTE IMMEDIATE FORMAT("""
      CREATE OR REPLACE TABLE `%s.gkm_change_log` (
        table_name       STRING,
        change_type      STRING,
        pk               STRING,
        baseline_release DATE,
        compare_release  DATE
      ) CLUSTER BY table_name, change_type
    """, rec.schema_name);

    SET i = 0;
    WHILE i < ARRAY_LENGTH(tracked) DO
      SET t = tracked[OFFSET(i)];
      SET i = i + 1;

      SET base_has = FALSE;
      IF base_schema IS NOT NULL THEN
        EXECUTE IMMEDIATE FORMAT(
          "SELECT COUNT(*) = 1 FROM `%s.INFORMATION_SCHEMA.TABLES` WHERE table_name = '%s'",
          base_schema, t.name) INTO base_has;
      END IF;

      IF NOT base_has THEN
        -- First run / no baseline table: every current record is Added.
        SET q = """
          INSERT INTO `{S}.gkm_change_log` (table_name, change_type, pk, baseline_release, compare_release)
          SELECT '{T}', 'A', CAST({PK} AS STRING), NULL, DATE '{CREL}'
          FROM `{S}.{T}`
          WHERE {F}
          GROUP BY {PK}
        """;
        SET q = REPLACE(q, '{F}', IFNULL(t.row_filter, 'TRUE'));
        SET q = REPLACE(q, '{PK}', t.pk);
        SET q = REPLACE(q, '{CREL}', CAST(cur_rel AS STRING));
        SET q = REPLACE(q, '{T}', t.name);
        SET q = REPLACE(q, '{S}', rec.schema_name);
        EXECUTE IMMEDIATE q;
      ELSE
        SET q = """
          INSERT INTO `{S}.gkm_change_log` (table_name, change_type, pk, baseline_release, compare_release)
          WITH cur AS (
            SELECT CAST({PK} AS STRING) AS pk, MIN(TO_JSON_STRING(t)) AS h
            FROM `{S}.{T}` t WHERE {F} GROUP BY {PK}
          ),
          base AS (
            SELECT CAST({PK} AS STRING) AS pk, MIN(TO_JSON_STRING(t)) AS h
            FROM `{BASE}.{T}` t WHERE {F} GROUP BY {PK}
          ),
          joined AS (
            SELECT COALESCE(cur.pk, base.pk) AS pk, cur.h AS ch, base.h AS bh
            FROM cur FULL OUTER JOIN base USING(pk)
          ),
          -- tier 1: keep only rows that are new, removed, or raw-byte different
          raw_changed AS (
            SELECT pk, ch, bh FROM joined
            WHERE bh IS NULL OR ch IS NULL OR ch != bh
          )
          SELECT
            '{T}',
            CASE WHEN bh IS NULL THEN 'A' WHEN ch IS NULL THEN 'D' ELSE 'U' END,
            pk,
            DATE '{BREL}',
            DATE '{CREL}'
          FROM raw_changed
          -- tier 2: canonicalize only the raw-different rows, so array-order noise
          -- does not create false 'U's
          WHERE bh IS NULL OR ch IS NULL
             OR `clinvar_ingest.canonicalize_json`(ch) != `clinvar_ingest.canonicalize_json`(bh)
        """;
        SET q = REPLACE(q, '{F}', IFNULL(t.row_filter, 'TRUE'));
        SET q = REPLACE(q, '{PK}', t.pk);
        SET q = REPLACE(q, '{BASE}', base_schema);
        SET q = REPLACE(q, '{BREL}', CAST(base_rel AS STRING));
        SET q = REPLACE(q, '{CREL}', CAST(cur_rel AS STRING));
        SET q = REPLACE(q, '{T}', t.name);
        SET q = REPLACE(q, '{S}', rec.schema_name);
        EXECUTE IMMEDIATE q;
      END IF;
    END WHILE;
  END FOR;
END;
