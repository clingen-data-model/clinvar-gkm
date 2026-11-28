-------------------------------------------------------------------------------
-- gkm_rcv_statement — build the three RCV statement outputs from a release:
--   gkm_dict_rcv_evidence_line  (from the 3 rcv agg tables)
--   gkm_dict_rcv_proposition    (from the 3 rcv agg tables + condition resolution)
--   gkm_dict_rcv                (UNION of the 3 per-layer statement temps)
--
-- Three entry points:
--   gkm_rcv_statement_proc(on_date, debug)              -> full rebuild (unchanged behavior)
--   gkm_rcv_statement_proc_incremental(on_date, debug)  -> incremental (carry-forward + merge)
--   gkm_rcv_statement_build(on_date, debug, incremental) -> internal implementation
--
-- Incremental strategy (see superpowers/plans/2026-08-08-incremental-gks-
-- downstream-plan-3-rcv-vcv.md, Chunk 3):
--   All three outputs are per-RCV-parent. They are built FROM the three rcv agg tables
--   (gkm_rcv_classification_agg / _priority_agg / _aggregate_contribution — each carries
--   rcv_accession) plus a condition-resolution temp (rcv_mapping ⋈ gkm_scv_condition_sets).
--   Only the RCV parents impacted by this release are recomputed; the rest are carried
--   forward from the baseline release. The impacted-parent set is the persistent {S}
--   table rcv_impacted_ids produced by gkm_rcvvcv_changed (membership-first over
--   scv_changed_ids ∪ scv_removed_ids plus rcv_mapping / rcv_accession diffs), the SAME
--   set that drove the agg tables (Chunk 2) — so the agg rows this proc reads for an
--   unimpacted RCV are byte-identical to baseline, and the deterministic statement
--   transform reproduces the baseline statement rows exactly.
--
--   {PFILTER} restricts each output's read of the agg tables (and the condition temp)
--   to impacted RCVs in incremental mode ('' in full). The per-layer statement temps
--   (which feed ONLY gkm_dict_rcv) are filtered too, so gkm_dict_rcv's stage is
--   impacted-only. In incremental mode each output is staged to {P}.stg_* and then
--   UNION-CTAS-merged into {S}: carry forward the baseline rows whose parent RCV is NOT
--   impacted AND still present in {S}.rcv_accession (so a removed RCV is not resurrected),
--   UNION ALL the freshly recomputed impacted rows.
--
--   pk-parse (the outputs have NO rcv_accession column — they UNION statement temps that
--   carry only id/type/…): the parent accession is recovered from the pk. Accessions
--   contain no '.' or '-'.
--     gkm_dict_rcv_evidence_line: id = '{RCV}.{ver}-…'  -> SPLIT(id, '.')[OFFSET(0)]
--     gkm_dict_rcv:               id = '{RCV}.{ver}-…'  -> SPLIT(id, '.')[OFFSET(0)]
--     gkm_dict_rcv_proposition:   key = '{RCV}-…'       -> SPLIT(key, '-')[OFFSET(0)]
--
--   Determinism: this proc has NO group-by / ANY_VALUE over the agg rows — the outputs
--   are row-wise projections of the (already-deterministic) agg tables, and the array
--   projections (ARRAY(SELECT … FROM UNNEST(…) WITH OFFSET o ORDER BY o)) preserve the
--   stored array order (UNNEST alone does not guarantee it). The
--   only representative pick is the condition temp's ROW_NUMBER() … ORDER BY scv_id,
--   condition_concept (total order), taken over member SCVs that resolve to a condition.
--
--   Pointer vs inline: subjectVariant (#/variation), proposition (#/<section>, the section from
--   gkm_proposition_section),
--   evidenceItems (#/scv, #/rcv) and hasEvidenceLines (#/evidenceLine) are all pointers.
--   The proposition's objectCondition is INLINE condition content (condition_concept
--   resolved from the RCV's representative member SCV via gkm_scv_condition_sets). This
--   is safe under carry-forward: an unimpacted RCV has no changed/removed member and an
--   unchanged rcv_mapping, so its deterministic representative SCV (min scv_id with a
--   resolvable condition) and that SCV's condition are unchanged; any member/mapping
--   change makes the RCV impacted and it is recomputed.
--
--   Version-invalidation: the guard falls back to a full rebuild when the baseline is
--   missing/incomplete, the impacted set / required inputs are absent, or the pipeline
--   gate_key mismatches. Call the *_incremental wrapper only when carry-forward is safe.
--
--   RCV id, version and dates (1.3.0, C3): every layer record of gkm_dict_rcv carries the
--   clinvarRcvId / clinvarRcvVersion extensions and `contributions` (record_* below), joined
--   from rcv_accession / rcv_accession_classification in the per-layer temps. Carry-forward assumes
--   they change only when the RCV is impacted (an rcv_accession diff or a member SCV change); the classification
--   tables are not diffed, so the full-vs-incremental oracle must confirm it. A pre-1.3.0 baseline
--   has no `contributions` column; its gate_key differs, so the first 1.3.0 build is full.
-------------------------------------------------------------------------------
CREATE OR REPLACE PROCEDURE `clinvar_ingest.gkm_rcv_statement_build`(on_date DATE, debug BOOL, incremental BOOL)
BEGIN
  DECLARE query_condition_data STRING;
  DECLARE query_classification STRING;
  DECLARE query_priority STRING;
  DECLARE query_agg_contribution STRING;
  DECLARE dict_rcv_evidence_line_query STRING;
  DECLARE dict_rcv_proposition_query STRING;
  DECLARE query_rcv_pre STRING;
  DECLARE query_merge STRING;
  DECLARE temp_create STRING;

  -- incremental control / fallback guard
  DECLARE eff_incremental BOOL DEFAULT FALSE;
  DECLARE baseline_schema STRING DEFAULT NULL;
  DECLARE base_ok BOOL DEFAULT FALSE;
  DECLARE diff_ok BOOL DEFAULT FALSE;
  DECLARE gate_ok BOOL DEFAULT FALSE;
  DECLARE stamps_exist BOOL DEFAULT FALSE;

  -- mode-dependent fragments ('' / real-table targets in full mode)
  DECLARE pf_agg STRING;       -- impacted-RCV filter on `agg.rcv_accession`
  DECLARE pf_cond STRING;      -- impacted-RCV filter on `rsl.rcv_accession` (condition temp)
  DECLARE el_head STRING;      -- gkm_dict_rcv_evidence_line target (real table vs stg temp)
  DECLARE prop_head STRING;    -- gkm_dict_rcv_proposition target
  DECLARE rcv_head STRING;     -- gkm_dict_rcv target

  -- C3 (1.3.0): the RCV record's id, version and evaluated date, the same on every layer record.
  -- The joins are 1:1: rcv_accession has one row per id, and rcv_accession_classification one row
  -- per (rcv_id, statement_type) (both checked on clinvar_2026_11_22_v2_7_1). A layer's ClinVar
  -- statement type is its proposition type's clinvar_proposition_types.statement_type_code. The
  -- classification's date sits in its agg_classification array; a few SomaticClinicalImpact RCVs
  -- have several entries (one per assertion type), and one had two different dates, so the
  -- evaluated date is the latest. RCVs have no created or updated date. The version is required,
  -- so a layer whose RCV is missing from rcv_accession stops the build. No date leaves [] (omitted).
  DECLARE record_extensions STRING DEFAULT """[
            STRUCT('clinvarRcvId' AS name, agg.rcv_accession AS value),
            STRUCT('clinvarRcvVersion' AS name,
              IF(ra.id IS NULL,
                ERROR(FORMAT('RCV %s (layer %s) is not in rcv_accession', agg.rcv_accession, agg.id)),
                CAST(ra.version AS STRING)) AS value)
          ]""";
  DECLARE record_contributions STRING DEFAULT """IF(rac.date_last_evaluated IS NULL, [],
          [STRUCT('Contribution' AS type, rac.date_last_evaluated AS date, 'evaluated' AS activityType)]
        ) AS contributions""";
  DECLARE record_joins STRING DEFAULT """LEFT JOIN `{S}.rcv_accession` ra ON ra.id = agg.rcv_accession
      LEFT JOIN (
        SELECT rcv_id, statement_type,
          (SELECT MAX(c.date_last_evaluated) FROM UNNEST(agg_classification) c) AS date_last_evaluated
        FROM `{S}.rcv_accession_classification`
      ) rac ON rac.rcv_id = agg.rcv_accession AND rac.statement_type = cpt.statement_type_code""";

  IF debug THEN
    SET temp_create = 'CREATE OR REPLACE TABLE';
  ELSE
    SET temp_create = 'CREATE TEMP TABLE';
  END IF;

  FOR rec IN (SELECT s.schema_name, s.prev_release_date FROM `clinvar_ingest.schema_on`(on_date) AS s)
  DO

    -----------------------------------------------------------------------
    -- Resolve baseline + fallback guard: incremental is only safe when the prior
    -- release exists with all three statement outputs, the current release has the
    -- impacted-parent set + the agg tables (and the condition-resolution inputs), AND
    -- the pipeline gate_key matches the baseline. Otherwise fall back to full.
    -----------------------------------------------------------------------
    SET eff_incremental = FALSE;
    SET baseline_schema = NULL;
    SET base_ok = FALSE;
    SET diff_ok = FALSE;
    SET gate_ok = FALSE;
    SET stamps_exist = FALSE;

    IF incremental AND rec.prev_release_date IS NOT NULL THEN
      SET baseline_schema = (
        SELECT s2.schema_name FROM `clinvar_ingest.schema_on`(rec.prev_release_date) AS s2 LIMIT 1
      );
    END IF;

    IF baseline_schema IS NOT NULL THEN
      -- baseline must have all 3 statement outputs
      EXECUTE IMMEDIATE FORMAT("""
        SELECT (SELECT COUNT(*) FROM `%s.INFORMATION_SCHEMA.TABLES`
                WHERE table_name IN ('gkm_dict_rcv_evidence_line','gkm_dict_rcv_proposition',
                  'gkm_dict_rcv')) = 3
      """, baseline_schema) INTO base_ok;

      -- current release must have the impacted-parent set, the three agg tables it reads,
      -- and the condition-resolution + removed-RCV inputs.
      EXECUTE IMMEDIATE FORMAT("""
        SELECT (SELECT COUNT(*) FROM `%s.INFORMATION_SCHEMA.TABLES`
                WHERE table_name IN ('rcv_impacted_ids','gkm_rcv_classification_agg',
                  'gkm_rcv_priority_agg','gkm_rcv_aggregate_contribution','rcv_mapping',
                  'gkm_scv_condition_sets','gkm_dict_condition_set','rcv_accession')) = 8
      """, rec.schema_name) INTO diff_ok;

      -- version gate — TWO statements. BigQuery resolves table refs at analysis time and
      -- does NOT short-circuit that resolution, so a single combined statement referencing
      -- {base}.gkm_pipeline_version would ERROR (not return FALSE) when a pre-feature
      -- baseline lacks the stamp. First confirm both stamps exist; only then compare gate_key.
      EXECUTE IMMEDIATE FORMAT("""
        SELECT
          (SELECT COUNT(*) FROM `%s.INFORMATION_SCHEMA.TABLES` WHERE table_name='gkm_pipeline_version')=1
          AND
          (SELECT COUNT(*) FROM `%s.INFORMATION_SCHEMA.TABLES` WHERE table_name='gkm_pipeline_version')=1
      """, baseline_schema, rec.schema_name) INTO stamps_exist;
      IF stamps_exist THEN
        EXECUTE IMMEDIATE FORMAT("""
          SELECT (SELECT gate_key FROM `%s.gkm_pipeline_version`)
               = (SELECT gate_key FROM `%s.gkm_pipeline_version`)
        """, baseline_schema, rec.schema_name) INTO gate_ok;
        -- an empty stamp table yields NULL; NULL-strict so the guard falls back to full
        SET gate_ok = IFNULL(gate_ok, FALSE);
      END IF;

      SET eff_incremental = base_ok AND diff_ok AND gate_ok;
    END IF;

    -----------------------------------------------------------------------
    -- Mode-dependent fragments. In full mode all filters are empty and each output
    -- writes straight to its {S} table. In incremental mode reads of the agg tables +
    -- condition temp are filtered to impacted RCVs, each output is staged to {P}.stg_*,
    -- and the merge carries forward the unimpacted baseline rows.
    -----------------------------------------------------------------------
    IF eff_incremental THEN
      SET pf_agg  = 'AND agg.rcv_accession IN (SELECT rcv_accession FROM `{S}.rcv_impacted_ids`)';
      SET pf_cond = 'AND rsl.rcv_accession IN (SELECT rcv_accession FROM `{S}.rcv_impacted_ids`)';
      SET el_head   = '{CT} `{P}.stg_gkm_dict_rcv_evidence_line`';
      SET prop_head = '{CT} `{P}.stg_gkm_dict_rcv_proposition`';
      SET rcv_head  = '{CT} `{P}.stg_gkm_dict_rcv`';
    ELSE
      SET pf_agg  = '';
      SET pf_cond = '';
      SET el_head   = 'CREATE OR REPLACE TABLE `{S}.gkm_dict_rcv_evidence_line`';
      SET prop_head = 'CREATE OR REPLACE TABLE `{S}.gkm_dict_rcv_proposition`';
      SET rcv_head  = 'CREATE OR REPLACE TABLE `{S}.gkm_dict_rcv`';
    END IF;

    -- Clean up any persistent temp tables from a prior debug run
    IF NOT debug THEN
      CALL `clinvar_ingest.cleanup_temp_tables`(rec.schema_name, [
        'temp_rcv_condition_data',
        'temp_rcv_classification_statements', 'temp_rcv_priority_statements',
        'temp_rcv_agg_contribution_statements',
        'stg_gkm_dict_rcv_evidence_line', 'stg_gkm_dict_rcv_proposition', 'stg_gkm_dict_rcv'
      ]);
    END IF;

    -------------------------------------------------------------------------
    -- CONDITION DATA: Resolve condition concept per RCV via rcv_mapping
    -- Picks one representative SCV per RCV (deterministic: min scv_id among the member
    -- SCVs present in gkm_scv_condition_sets with a resolvable condition); produces a
    -- pointer to either the SCV's condition or conditionSet. Extensions are excluded.
    -- When no member SCV resolves, falls back to the RCV's own trait set (rcv_mapping).
    -- {PFILTER} restricts to impacted RCVs in incremental mode.
    -------------------------------------------------------------------------
    SET query_condition_data = REPLACE("""
      {CT} `{P}.temp_rcv_condition_data` AS
      WITH rcv_scv_condition AS (
        SELECT
          rsl.rcv_accession,
          rsl.scv_id,
          COALESCE(
            IF(scs.extensions.value_submitted_condition.condition IS NOT NULL, FORMAT('#/condition/%s', scs.extensions.value_submitted_condition.condition), NULL),
            IF(scs.extensions.value_submitted_condition.conditionSet IS NOT NULL, FORMAT('#/conditionSet/%s', scs.extensions.value_submitted_condition.conditionSet), NULL),
            IF(scs.extensions.value_submitted_condition_set.condition IS NOT NULL, FORMAT('#/condition/%s', scs.extensions.value_submitted_condition_set.condition), NULL),
            IF(scs.extensions.value_submitted_condition_set.conditionSet IS NOT NULL, FORMAT('#/conditionSet/%s', scs.extensions.value_submitted_condition_set.conditionSet), NULL)
          ) AS condition_concept
        FROM (
          SELECT rm.rcv_accession, scv_id
          FROM `{S}.rcv_mapping` rm
          CROSS JOIN UNNEST(rm.scv_accessions) AS scv_id
        ) rsl
        JOIN `{S}.gkm_scv_condition_sets` scs ON scs.scv_id = rsl.scv_id
        WHERE TRUE
          {PFILTER}
      ),
      -- Rank AFTER the join, over members that resolve to a condition: rcv_mapping can
      -- list an SCV that is no longer in the release; ranking before the join let that
      -- stale SCV win rn = 1 and then drop out of the inner join, leaving the RCV's
      -- propositions with no object.
      resolved AS (
        SELECT rcv_accession, condition_concept
        FROM rcv_scv_condition
        WHERE condition_concept IS NOT NULL
        QUALIFY ROW_NUMBER() OVER (PARTITION BY rcv_accession ORDER BY scv_id, condition_concept) = 1
      ),
      -- Fallback when no member SCV resolves a condition (e.g. every member listed in
      -- rcv_mapping is stale): the RCV's own trait set, resolved the way
      -- gkm_scv_condition_sets resolves an SCV's — a one-trait set to its #/condition/
      -- pointer, a larger set to its #/conditionSet/ pointer. A trait set missing from
      -- gkm_dict_condition_set gives no row, and the proposition build then fails loudly.
      fallback AS (
        SELECT
          rsl.rcv_accession,
          IF(ARRAY_LENGTH(ts.concepts) > 1, FORMAT('#/conditionSet/%s', ts.id), ts.concepts[SAFE_OFFSET(0)]) AS condition_concept
        FROM `{S}.rcv_mapping` rsl
        JOIN `{S}.gkm_dict_condition_set` ts
          ON ts.id = FORMAT('clinvar.traitset:%s', rsl.trait_set_id)
        WHERE TRUE
          {PFILTER}
        QUALIFY ROW_NUMBER() OVER (PARTITION BY rsl.rcv_accession ORDER BY rsl.trait_set_id) = 1
      )
      SELECT rcv_accession, condition_concept FROM resolved
      UNION ALL
      SELECT f.rcv_accession, f.condition_concept
      FROM fallback f
      WHERE f.condition_concept IS NOT NULL
        AND f.rcv_accession NOT IN (SELECT rcv_accession FROM resolved)
    """, '{PFILTER}', pf_cond);
    SET query_condition_data = REPLACE(query_condition_data, '{S}', rec.schema_name);
    SET query_condition_data = REPLACE(query_condition_data, '{CT}', temp_create);
    SET query_condition_data = REPLACE(query_condition_data, '{P}', IF(debug, rec.schema_name, '_SESSION'));
    EXECUTE IMMEDIATE query_condition_data;

    -------------------------------------------------------------------------
    -- GROUPING LAYER: CLASSIFICATION GROUPING
    -------------------------------------------------------------------------
    SET query_classification = REPLACE("""
      {CT} `{P}.temp_rcv_classification_statements` AS
      SELECT
        agg.id,

        -- Flattened GKS Payload
        'Statement' AS type,

        -- One SCV: its own direction. Several: the lookup direction of the aggregate label
        -- (gkm_*_proc agg_direction; #227).
        IF(ARRAY_LENGTH(agg.full_scv_ids) = 1,
          agg.scv_direction,
          agg.agg_direction
        ) AS direction,

        (SELECT s FROM UNNEST([STRUCT(
          'MappableConcept' AS type, 'Strength' AS conceptType,
          -- One SCV: its own strength. Several: the lookup strength of the aggregate label
          -- (gkm_*_proc agg_strength_name); none for a label without one (#226).
          IF(ARRAY_LENGTH(agg.full_scv_ids) = 1,
            agg.scv_strength_name,
            agg.agg_strength_name
          ) AS name
        )]) s WHERE s.name IS NOT NULL) AS strength,

        STRUCT('MappableConcept' AS type, 'Quality' AS conceptType, sl.label AS name) AS quality,

        -- classification: single MappableConcept for all submission levels
        STRUCT(
          'MappableConcept' AS type, 'Classification' AS conceptType,
          agg.actual_agg_classif_label AS name,
          -- Aggregate classification coding (gkm_*_proc agg_classif_coding); omitted when NULL
          IF(agg.agg_classif_coding.code IS NOT NULL,
            STRUCT(agg.agg_classif_coding.code AS code, agg.agg_classif_coding.system AS system),
            NULL
          ) AS primaryCoding,
          IF(
            agg.agg_label_conflicting_explanation IS NOT NULL AND agg.agg_label_conflicting_explanation != '',
            [STRUCT('conflictingExplanation' AS name, agg.agg_label_conflicting_explanation AS value)],
            CAST(NULL AS ARRAY<STRUCT<name STRING, value STRING>>)
          ) AS extensions
        ) AS classification,

        -- Section from the canonical mapping (gkm-proposition-section-func.sql), on the same resolved
        -- type the proposition record carries (the dict build's IFNULL fallback to Undefined).
        FORMAT('#/%s/%s',
          `clinvar_ingest.gkm_proposition_section`(IFNULL(cpt.gks_type, 'ClinvarUndefinedProposition')),
          agg.prop_id) AS proposition,

        -- C3: the RCV id and version on every layer record, then the review status
        ARRAY_CONCAT(
          {RECORD_EXTENSIONS},
          IF(
            agg.aggregate_review_status IS NOT NULL,
            [STRUCT('clinvarReviewStatus' AS name, agg.aggregate_review_status AS value)],
            []
          )
        ) AS extensions,

        {RECORD_CONTRIBUTIONS},

        [FORMAT('#/evidenceLine/%s.contributing', agg.id)] AS hasEvidenceLines

      FROM `{S}.gkm_rcv_classification_agg` agg
      LEFT JOIN `clinvar_ingest.clinvar_proposition_types` cpt ON agg.prop_type = cpt.code
      {RECORD_JOINS}
      LEFT JOIN `clinvar_ingest.submission_level` sl ON agg.submission_level = sl.code
      WHERE TRUE
        {PFILTER}
    """, '{PFILTER}', pf_agg);
    SET query_classification = REPLACE(query_classification, '{RECORD_EXTENSIONS}', record_extensions);
    SET query_classification = REPLACE(query_classification, '{RECORD_CONTRIBUTIONS}', record_contributions);
    SET query_classification = REPLACE(query_classification, '{RECORD_JOINS}', record_joins);
    SET query_classification = REPLACE(query_classification, '{S}', rec.schema_name);
    SET query_classification = REPLACE(query_classification, '{CT}', temp_create);
    SET query_classification = REPLACE(query_classification, '{P}', IF(debug, rec.schema_name, '_SESSION'));
    EXECUTE IMMEDIATE query_classification;


    -------------------------------------------------------------------------
    -- GROUPING LAYER: PRIORITY GROUPING (Somatic only)
    -------------------------------------------------------------------------
    SET query_priority = REPLACE("""
      {CT} `{P}.temp_rcv_priority_statements` AS
      SELECT
        agg.id,

        'Statement' AS type,

        -- the lookup direction of the layer's label (gkm_*_proc agg_direction; #227)
        agg.agg_direction AS direction,

        (SELECT s FROM UNNEST([STRUCT(
          'MappableConcept' AS type, 'Strength' AS conceptType,
          -- the lookup strength of the layer's label (gkm_*_proc agg_strength_name; #226)
          agg.agg_strength_name AS name
        )]) s WHERE s.name IS NOT NULL) AS strength,

        STRUCT('MappableConcept' AS type, 'Quality' AS conceptType, sl.label AS name) AS quality,

        STRUCT(
          'MappableConcept' AS type, 'Classification' AS conceptType,
          agg.agg_label AS name,
          -- Aggregate classification coding (gkm_*_proc agg_classif_coding); omitted when NULL
          IF(agg.agg_classif_coding.code IS NOT NULL,
            STRUCT(agg.agg_classif_coding.code AS code, agg.agg_classif_coding.system AS system),
            NULL
          ) AS primaryCoding,
          IF(
            agg.agg_label_conflicting_explanation IS NOT NULL AND agg.agg_label_conflicting_explanation != '',
            [STRUCT('conflictingExplanation' AS name, agg.agg_label_conflicting_explanation AS value)],
            CAST(NULL AS ARRAY<STRUCT<name STRING, value STRING>>)
          ) AS extensions
        ) AS classification,

        -- Section from the canonical mapping (gkm-proposition-section-func.sql), on the same resolved
        -- type the proposition record carries (the dict build's IFNULL fallback to Undefined).
        FORMAT('#/%s/%s',
          `clinvar_ingest.gkm_proposition_section`(IFNULL(cpt.gks_type, 'ClinvarUndefinedProposition')),
          agg.prop_id) AS proposition,

        -- C3: the RCV id and version on every layer record, then the review status
        ARRAY_CONCAT(
          {RECORD_EXTENSIONS},
          IF(
            agg.aggregate_review_status IS NOT NULL,
            [STRUCT('clinvarReviewStatus' AS name, agg.aggregate_review_status AS value)],
            []
          )
        ) AS extensions,

        {RECORD_CONTRIBUTIONS},

        ARRAY_CONCAT(
          [FORMAT('#/evidenceLine/%s.contributing', agg.id)],
          IF(ARRAY_LENGTH(agg.non_contributing_statement_ids) > 0,
            [FORMAT('#/evidenceLine/%s.non-contributing', agg.id)],
            []
          )
        ) AS hasEvidenceLines

      FROM `{S}.gkm_rcv_priority_agg` agg
      LEFT JOIN `clinvar_ingest.clinvar_proposition_types` cpt ON agg.prop_type = cpt.code
      {RECORD_JOINS}
      LEFT JOIN `clinvar_ingest.submission_level` sl ON agg.submission_level = sl.code
      WHERE TRUE
        {PFILTER}
    """, '{PFILTER}', pf_agg);
    SET query_priority = REPLACE(query_priority, '{RECORD_EXTENSIONS}', record_extensions);
    SET query_priority = REPLACE(query_priority, '{RECORD_CONTRIBUTIONS}', record_contributions);
    SET query_priority = REPLACE(query_priority, '{RECORD_JOINS}', record_joins);
    SET query_priority = REPLACE(query_priority, '{S}', rec.schema_name);
    SET query_priority = REPLACE(query_priority, '{CT}', temp_create);
    SET query_priority = REPLACE(query_priority, '{P}', IF(debug, rec.schema_name, '_SESSION'));
    EXECUTE IMMEDIATE query_priority;

    -------------------------------------------------------------------------
    -- AGGREGATE CONTRIBUTION LAYER
    -------------------------------------------------------------------------
    SET query_agg_contribution = REPLACE("""
      {CT} `{P}.temp_rcv_agg_contribution_statements` AS
      SELECT
        agg.id,

        'Statement' AS type,

        -- the lookup direction of the layer's label (gkm_*_proc agg_direction; #227)
        agg.agg_direction AS direction,

        (SELECT s FROM UNNEST([STRUCT(
          'MappableConcept' AS type, 'Strength' AS conceptType,
          -- the lookup strength of the layer's label (gkm_*_proc agg_strength_name; #226)
          agg.agg_strength_name AS name
        )]) s WHERE s.name IS NOT NULL) AS strength,

        STRUCT('MappableConcept' AS type, 'Quality' AS conceptType, agg.contributing_submission_level_label AS name) AS quality,

        STRUCT(
          'MappableConcept' AS type, 'Classification' AS conceptType,
          agg.agg_label AS name,
          -- Aggregate classification coding (gkm_*_proc agg_classif_coding); omitted when NULL
          IF(agg.agg_classif_coding.code IS NOT NULL,
            STRUCT(agg.agg_classif_coding.code AS code, agg.agg_classif_coding.system AS system),
            NULL
          ) AS primaryCoding,
          IF(
            agg.agg_label_conflicting_explanation IS NOT NULL AND agg.agg_label_conflicting_explanation != '',
            [STRUCT('conflictingExplanation' AS name, agg.agg_label_conflicting_explanation AS value)],
            CAST(NULL AS ARRAY<STRUCT<name STRING, value STRING>>)
          ) AS extensions
        ) AS classification,

        -- Section from the canonical mapping (gkm-proposition-section-func.sql), on the same resolved
        -- type the proposition record carries (the dict build's IFNULL fallback to Undefined).
        FORMAT('#/%s/%s',
          `clinvar_ingest.gkm_proposition_section`(IFNULL(cpt.gks_type, 'ClinvarUndefinedProposition')),
          agg.prop_id) AS proposition,

        -- C3: the RCV id and version on every layer record, then the review status
        ARRAY_CONCAT(
          {RECORD_EXTENSIONS},
          IF(
            agg.aggregate_review_status IS NOT NULL,
            [STRUCT('clinvarReviewStatus' AS name, agg.aggregate_review_status AS value)],
            []
          )
        ) AS extensions,

        {RECORD_CONTRIBUTIONS},

        ARRAY_CONCAT(
          [FORMAT('#/evidenceLine/%s.contributing', agg.id)],
          IF(agg.non_contributing_details IS NOT NULL AND ARRAY_LENGTH(agg.non_contributing_details) > 0,
            [FORMAT('#/evidenceLine/%s.non-contributing', agg.id)],
            []
          )
        ) AS hasEvidenceLines

      FROM `{S}.gkm_rcv_aggregate_contribution` agg
      LEFT JOIN `clinvar_ingest.clinvar_proposition_types` cpt ON agg.prop_type = cpt.code
      {RECORD_JOINS}
      WHERE TRUE
        {PFILTER}
    """, '{PFILTER}', pf_agg);
    SET query_agg_contribution = REPLACE(query_agg_contribution, '{RECORD_EXTENSIONS}', record_extensions);
    SET query_agg_contribution = REPLACE(query_agg_contribution, '{RECORD_CONTRIBUTIONS}', record_contributions);
    SET query_agg_contribution = REPLACE(query_agg_contribution, '{RECORD_JOINS}', record_joins);
    SET query_agg_contribution = REPLACE(query_agg_contribution, '{S}', rec.schema_name);
    SET query_agg_contribution = REPLACE(query_agg_contribution, '{CT}', temp_create);
    SET query_agg_contribution = REPLACE(query_agg_contribution, '{P}', IF(debug, rec.schema_name, '_SESSION'));
    EXECUTE IMMEDIATE query_agg_contribution;

    -------------------------------------------------------------------------
    -- Dictionary table - RCV evidence lines
    -- Extracts evidence lines from all 3 statement layers into flat rows.
    -- Classification: 1 Contributing evidence line per statement (SCV items)
    -- Priority/Aggregate: Contributing + optional Non-contributing (RCV items)
    -- {EL_HEAD}: real table in full mode, {P}.stg_* in incremental. {PFILTER} restricts
    -- each arm to impacted RCVs (accession carried in agg.rcv_accession).
    -------------------------------------------------------------------------
    SET dict_rcv_evidence_line_query = REPLACE("""
      {EL_HEAD}
      AS
      -- Classification layer: always 1 Contributing evidence line
      SELECT
        FORMAT('%s.contributing', agg.id) AS id,
        'EvidenceLine' AS type,
        'supports' AS directionOfEvidenceProvided,
        STRUCT('MappableConcept' AS type, 'Strength' AS conceptType, 'Contributing' AS name) AS strengthOfEvidenceProvided,
        ARRAY(
          SELECT FORMAT('#/scv/clinvar.submission:%s', scv_id)
          FROM UNNEST(agg.full_scv_ids) AS scv_id WITH OFFSET o
          ORDER BY o
        ) AS hasEvidenceItems
      FROM `{S}.gkm_rcv_classification_agg` agg
      WHERE TRUE
        {PFILTER}

      UNION ALL

      -- Priority layer: Contributing evidence line
      SELECT
        FORMAT('%s.contributing', agg.id) AS id,
        'EvidenceLine' AS type,
        'supports' AS directionOfEvidenceProvided,
        STRUCT('MappableConcept' AS type, 'Strength' AS conceptType, 'Contributing' AS name) AS strengthOfEvidenceProvided,
        ARRAY(
          SELECT FORMAT('#/rcv/%s', stmt_id)
          FROM UNNEST(agg.contributing_statement_ids) AS stmt_id WITH OFFSET o
          ORDER BY o
        ) AS hasEvidenceItems
      FROM `{S}.gkm_rcv_priority_agg` agg
      WHERE TRUE
        {PFILTER}

      UNION ALL

      -- Priority layer: Non-contributing evidence line (only when items exist)
      SELECT
        FORMAT('%s.non-contributing', agg.id) AS id,
        'EvidenceLine' AS type,
        'neutral' AS directionOfEvidenceProvided,
        STRUCT('MappableConcept' AS type, 'Strength' AS conceptType, 'Non-contributing' AS name) AS strengthOfEvidenceProvided,
        ARRAY(
          SELECT FORMAT('#/rcv/%s', stmt_id)
          FROM UNNEST(agg.non_contributing_statement_ids) AS stmt_id WITH OFFSET o
          ORDER BY o
        ) AS hasEvidenceItems
      FROM `{S}.gkm_rcv_priority_agg` agg
      WHERE ARRAY_LENGTH(agg.non_contributing_statement_ids) > 0
        {PFILTER}

      UNION ALL

      -- Aggregate layer: Contributing evidence line
      SELECT
        FORMAT('%s.contributing', agg.id) AS id,
        'EvidenceLine' AS type,
        'supports' AS directionOfEvidenceProvided,
        STRUCT('MappableConcept' AS type, 'Strength' AS conceptType, 'Contributing' AS name) AS strengthOfEvidenceProvided,
        [FORMAT('#/rcv/%s', agg.contributing_layer_id)] AS hasEvidenceItems
      FROM `{S}.gkm_rcv_aggregate_contribution` agg
      WHERE TRUE
        {PFILTER}

      UNION ALL

      -- Aggregate layer: Non-contributing evidence line (only when items exist)
      SELECT
        FORMAT('%s.non-contributing', agg.id) AS id,
        'EvidenceLine' AS type,
        'neutral' AS directionOfEvidenceProvided,
        STRUCT('MappableConcept' AS type, 'Strength' AS conceptType, 'Non-contributing' AS name) AS strengthOfEvidenceProvided,
        ARRAY(
          SELECT FORMAT('#/rcv/%s', nc.layer_id)
          FROM UNNEST(agg.non_contributing_details) AS nc WITH OFFSET o
          ORDER BY o
        ) AS hasEvidenceItems
      FROM `{S}.gkm_rcv_aggregate_contribution` agg
      WHERE agg.non_contributing_details IS NOT NULL AND ARRAY_LENGTH(agg.non_contributing_details) > 0
        {PFILTER}
    """, '{EL_HEAD}', el_head);
    SET dict_rcv_evidence_line_query = REPLACE(dict_rcv_evidence_line_query, '{PFILTER}', pf_agg);
    SET dict_rcv_evidence_line_query = REPLACE(dict_rcv_evidence_line_query, '{S}', rec.schema_name);
    SET dict_rcv_evidence_line_query = REPLACE(dict_rcv_evidence_line_query, '{CT}', temp_create);
    SET dict_rcv_evidence_line_query = REPLACE(dict_rcv_evidence_line_query, '{P}', IF(debug, rec.schema_name, '_SESSION'));
    EXECUTE IMMEDIATE dict_rcv_evidence_line_query;

    -------------------------------------------------------------------------
    -- Dictionary table - RCV propositions (keyed by proposition id)
    -- Collects propositions from all 3 layers (classification, priority, agg).
    -- {PROP_HEAD}: real table in full mode, {P}.stg_* in incremental. {PFILTER} restricts
    -- each arm to impacted RCVs; objectCondition is resolved from the impacted-filtered
    -- temp_rcv_condition_data.
    -------------------------------------------------------------------------
    SET dict_rcv_proposition_query = REPLACE("""
      {PROP_HEAD}
      AS
      SELECT
        agg.prop_id as key,
        JSON_STRIP_NULLS(TO_JSON(STRUCT(
          IFNULL(cpt.gks_type, 'ClinvarUndefinedProposition') AS type,
          agg.prop_id AS id,
          FORMAT('#/variation/clinvar:%s', agg.variation_id) AS subject,
          CASE cpt.gks_type
            WHEN 'VariantPathogenicityProposition' THEN 'isCausalFor'
            WHEN 'VariantOncogenicityProposition' THEN 'isOncogenicFor'
            WHEN 'VariantClinicalSignificanceProposition' THEN 'hasClinicalSignificanceFor'
            WHEN 'ClinvarAffectsProposition' THEN 'hasAffectFor'
            WHEN 'ClinvarAssociationProposition' THEN 'isAssociatedWith'
            WHEN 'ClinvarConfersSensitivityProposition' THEN 'confersSensitivityFor'
            WHEN 'ClinvarConflictingDataFromSubmitterProposition' THEN 'isConflictingDataFromSubmittersFor'
            WHEN 'ClinvarDrugResponseProposition' THEN 'hasDrugResponseFor'
            WHEN 'ClinvarNotProvidedProposition' THEN 'hasNoProvidedClassificationFor'
            WHEN 'ClinvarOtherProposition' THEN 'isClinvarOtherAssociationFor'
            WHEN 'ClinvarProtectiveProposition' THEN 'isProtectiveFor'
            WHEN 'ClinvarRiskFactorProposition' THEN 'isRiskFactorFor'
            ELSE 'isClinvarUndefinedAssociationFor'
          END AS predicate,
          -- base class requires object: fail the build rather than ship a proposition without one
          IF(rcd.condition_concept IS NOT NULL, rcd.condition_concept,
             ERROR(FORMAT('RCV proposition %s has no object: no condition resolved for %s', agg.prop_id, agg.rcv_accession))) AS object
        )), remove_empty => TRUE) as value
      FROM `{S}.gkm_rcv_classification_agg` agg
      LEFT JOIN `clinvar_ingest.clinvar_proposition_types` cpt ON agg.prop_type = cpt.code
      LEFT JOIN {P}.temp_rcv_condition_data rcd ON rcd.rcv_accession = agg.rcv_accession
      WHERE TRUE
        {PFILTER}
      UNION ALL
      SELECT
        agg.prop_id as key,
        JSON_STRIP_NULLS(TO_JSON(STRUCT(
          IFNULL(cpt.gks_type, 'ClinvarUndefinedProposition') AS type,
          agg.prop_id AS id,
          FORMAT('#/variation/clinvar:%s', agg.variation_id) AS subject,
          CASE cpt.gks_type
            WHEN 'VariantPathogenicityProposition' THEN 'isCausalFor'
            WHEN 'VariantOncogenicityProposition' THEN 'isOncogenicFor'
            WHEN 'VariantClinicalSignificanceProposition' THEN 'hasClinicalSignificanceFor'
            WHEN 'ClinvarAffectsProposition' THEN 'hasAffectFor'
            WHEN 'ClinvarAssociationProposition' THEN 'isAssociatedWith'
            WHEN 'ClinvarConfersSensitivityProposition' THEN 'confersSensitivityFor'
            WHEN 'ClinvarConflictingDataFromSubmitterProposition' THEN 'isConflictingDataFromSubmittersFor'
            WHEN 'ClinvarDrugResponseProposition' THEN 'hasDrugResponseFor'
            WHEN 'ClinvarNotProvidedProposition' THEN 'hasNoProvidedClassificationFor'
            WHEN 'ClinvarOtherProposition' THEN 'isClinvarOtherAssociationFor'
            WHEN 'ClinvarProtectiveProposition' THEN 'isProtectiveFor'
            WHEN 'ClinvarRiskFactorProposition' THEN 'isRiskFactorFor'
            ELSE 'isClinvarUndefinedAssociationFor'
          END AS predicate,
          -- base class requires object: fail the build rather than ship a proposition without one
          IF(rcd.condition_concept IS NOT NULL, rcd.condition_concept,
             ERROR(FORMAT('RCV proposition %s has no object: no condition resolved for %s', agg.prop_id, agg.rcv_accession))) AS object
        )), remove_empty => TRUE) as value
      FROM `{S}.gkm_rcv_priority_agg` agg
      LEFT JOIN `clinvar_ingest.clinvar_proposition_types` cpt ON agg.prop_type = cpt.code
      LEFT JOIN {P}.temp_rcv_condition_data rcd ON rcd.rcv_accession = agg.rcv_accession
      WHERE TRUE
        {PFILTER}
      UNION ALL
      SELECT
        agg.prop_id as key,
        JSON_STRIP_NULLS(TO_JSON(STRUCT(
          IFNULL(cpt.gks_type, 'ClinvarUndefinedProposition') AS type,
          agg.prop_id AS id,
          FORMAT('#/variation/clinvar:%s', agg.variation_id) AS subject,
          CASE cpt.gks_type
            WHEN 'VariantPathogenicityProposition' THEN 'isCausalFor'
            WHEN 'VariantOncogenicityProposition' THEN 'isOncogenicFor'
            WHEN 'VariantClinicalSignificanceProposition' THEN 'hasClinicalSignificanceFor'
            WHEN 'ClinvarAffectsProposition' THEN 'hasAffectFor'
            WHEN 'ClinvarAssociationProposition' THEN 'isAssociatedWith'
            WHEN 'ClinvarConfersSensitivityProposition' THEN 'confersSensitivityFor'
            WHEN 'ClinvarConflictingDataFromSubmitterProposition' THEN 'isConflictingDataFromSubmittersFor'
            WHEN 'ClinvarDrugResponseProposition' THEN 'hasDrugResponseFor'
            WHEN 'ClinvarNotProvidedProposition' THEN 'hasNoProvidedClassificationFor'
            WHEN 'ClinvarOtherProposition' THEN 'isClinvarOtherAssociationFor'
            WHEN 'ClinvarProtectiveProposition' THEN 'isProtectiveFor'
            WHEN 'ClinvarRiskFactorProposition' THEN 'isRiskFactorFor'
            ELSE 'isClinvarUndefinedAssociationFor'
          END AS predicate,
          -- base class requires object: fail the build rather than ship a proposition without one
          IF(rcd.condition_concept IS NOT NULL, rcd.condition_concept,
             ERROR(FORMAT('RCV proposition %s has no object: no condition resolved for %s', agg.prop_id, agg.rcv_accession))) AS object
        )), remove_empty => TRUE) as value
      FROM `{S}.gkm_rcv_aggregate_contribution` agg
      LEFT JOIN `clinvar_ingest.clinvar_proposition_types` cpt ON agg.prop_type = cpt.code
      LEFT JOIN {P}.temp_rcv_condition_data rcd ON rcd.rcv_accession = agg.rcv_accession
      WHERE TRUE
        {PFILTER}
    """, '{PROP_HEAD}', prop_head);
    SET dict_rcv_proposition_query = REPLACE(dict_rcv_proposition_query, '{PFILTER}', pf_agg);
    SET dict_rcv_proposition_query = REPLACE(dict_rcv_proposition_query, '{S}', rec.schema_name);
    SET dict_rcv_proposition_query = REPLACE(dict_rcv_proposition_query, '{CT}', temp_create);
    SET dict_rcv_proposition_query = REPLACE(dict_rcv_proposition_query, '{P}', IF(debug, rec.schema_name, '_SESSION'));
    EXECUTE IMMEDIATE dict_rcv_proposition_query;

    -------------------------------------------------------------------------
    -- FINAL: RCV statement (all statement layers). The three per-layer statement temps
    -- are already impacted-filtered in incremental mode, so this UNION is impacted-only.
    -- {RCV_HEAD}: real table in full mode, {P}.stg_* in incremental.
    -------------------------------------------------------------------------
    SET query_rcv_pre = REPLACE("""
      {RCV_HEAD} AS
      SELECT * FROM `{P}.temp_rcv_agg_contribution_statements`
      UNION ALL
      SELECT * FROM `{P}.temp_rcv_classification_statements`
      UNION ALL
      SELECT * FROM `{P}.temp_rcv_priority_statements`
    """, '{RCV_HEAD}', rcv_head);
    SET query_rcv_pre = REPLACE(query_rcv_pre, '{S}', rec.schema_name);
    SET query_rcv_pre = REPLACE(query_rcv_pre, '{CT}', temp_create);
    SET query_rcv_pre = REPLACE(query_rcv_pre, '{P}', IF(debug, rec.schema_name, '_SESSION'));
    EXECUTE IMMEDIATE query_rcv_pre;

    -----------------------------------------------------------------------
    -- Incremental only: UNION-CTAS carry-forward merge for each of the three outputs.
    -- The outputs have NO rcv_accession column, so the parent accession is parsed from
    -- the pk (accessions contain no '.' or '-'). Carry forward the baseline rows whose
    -- parsed accession is NOT impacted (NULL-safe LEFT JOIN anti-join) AND still present
    -- in the current {S}.rcv_accession (so a removed RCV is not resurrected). UNION ALL
    -- the freshly recomputed impacted rows from {P}.stg_*. Explicit column lists so any
    -- schema/column-order drift errors instead of silently corrupting.
    -----------------------------------------------------------------------
    IF eff_incremental THEN

      -- gkm_dict_rcv_evidence_line: id = '{RCV}.{ver}-…' -> SPLIT(id,'.')[OFFSET(0)]
      SET query_merge = REPLACE("""
        CREATE OR REPLACE TABLE `{S}.gkm_dict_rcv_evidence_line` AS
        SELECT
          b.id, b.type, b.directionOfEvidenceProvided, b.strengthOfEvidenceProvided, b.hasEvidenceItems
        FROM `{BASE}.gkm_dict_rcv_evidence_line` b
        LEFT JOIN `{S}.rcv_impacted_ids` imp ON imp.rcv_accession = SPLIT(b.id, '.')[OFFSET(0)]
        WHERE imp.rcv_accession IS NULL
          AND SPLIT(b.id, '.')[OFFSET(0)] IN (SELECT id FROM `{S}.rcv_accession`)
        UNION ALL
        SELECT
          id, type, directionOfEvidenceProvided, strengthOfEvidenceProvided, hasEvidenceItems
        FROM `{P}.stg_gkm_dict_rcv_evidence_line`
      """, '{BASE}', baseline_schema);
      SET query_merge = REPLACE(query_merge, '{P}', IF(debug, rec.schema_name, '_SESSION'));
      SET query_merge = REPLACE(query_merge, '{S}', rec.schema_name);
      EXECUTE IMMEDIATE query_merge;

      -- gkm_dict_rcv_proposition: key = '{RCV}-…' -> SPLIT(key,'-')[OFFSET(0)]
      SET query_merge = REPLACE("""
        CREATE OR REPLACE TABLE `{S}.gkm_dict_rcv_proposition` AS
        SELECT
          b.key, b.value
        FROM `{BASE}.gkm_dict_rcv_proposition` b
        LEFT JOIN `{S}.rcv_impacted_ids` imp ON imp.rcv_accession = SPLIT(b.key, '-')[OFFSET(0)]
        WHERE imp.rcv_accession IS NULL
          AND SPLIT(b.key, '-')[OFFSET(0)] IN (SELECT id FROM `{S}.rcv_accession`)
        UNION ALL
        SELECT
          key, value
        FROM `{P}.stg_gkm_dict_rcv_proposition`
      """, '{BASE}', baseline_schema);
      SET query_merge = REPLACE(query_merge, '{P}', IF(debug, rec.schema_name, '_SESSION'));
      SET query_merge = REPLACE(query_merge, '{S}', rec.schema_name);
      EXECUTE IMMEDIATE query_merge;

      -- gkm_dict_rcv: id = '{RCV}.{ver}-…' -> SPLIT(id,'.')[OFFSET(0)]
      SET query_merge = REPLACE("""
        CREATE OR REPLACE TABLE `{S}.gkm_dict_rcv` AS
        SELECT
          b.id, b.type, b.direction, b.strength, b.quality, b.classification,
          b.proposition, b.extensions, b.contributions, b.hasEvidenceLines
        FROM `{BASE}.gkm_dict_rcv` b
        LEFT JOIN `{S}.rcv_impacted_ids` imp ON imp.rcv_accession = SPLIT(b.id, '.')[OFFSET(0)]
        WHERE imp.rcv_accession IS NULL
          AND SPLIT(b.id, '.')[OFFSET(0)] IN (SELECT id FROM `{S}.rcv_accession`)
        UNION ALL
        SELECT
          id, type, direction, strength, quality, classification,
          proposition, extensions, contributions, hasEvidenceLines
        FROM `{P}.stg_gkm_dict_rcv`
      """, '{BASE}', baseline_schema);
      SET query_merge = REPLACE(query_merge, '{P}', IF(debug, rec.schema_name, '_SESSION'));
      SET query_merge = REPLACE(query_merge, '{S}', rec.schema_name);
      EXECUTE IMMEDIATE query_merge;

    END IF;

    -- Drop temp tables when not in debug mode
    IF NOT debug THEN
      DROP TABLE IF EXISTS _SESSION.temp_rcv_condition_data;
      DROP TABLE IF EXISTS _SESSION.temp_rcv_classification_statements;
      DROP TABLE IF EXISTS _SESSION.temp_rcv_priority_statements;
      DROP TABLE IF EXISTS _SESSION.temp_rcv_agg_contribution_statements;
      IF eff_incremental THEN
        DROP TABLE IF EXISTS _SESSION.stg_gkm_dict_rcv_evidence_line;
        DROP TABLE IF EXISTS _SESSION.stg_gkm_dict_rcv_proposition;
        DROP TABLE IF EXISTS _SESSION.stg_gkm_dict_rcv;
      END IF;
    END IF;

  END FOR;
END;


-- Full rebuild (unchanged public signature/behavior)
CREATE OR REPLACE PROCEDURE `clinvar_ingest.gkm_rcv_statement_proc`(on_date DATE, debug BOOL)
BEGIN
  CALL `clinvar_ingest.gkm_rcv_statement_build`(on_date, debug, FALSE);
END;


-- Incremental rebuild (carry-forward + merge). Guarded: falls back to full when the
-- baseline is missing/incomplete, the impacted set / required inputs are missing, or the
-- pipeline gate mismatches.
CREATE OR REPLACE PROCEDURE `clinvar_ingest.gkm_rcv_statement_proc_incremental`(on_date DATE, debug BOOL)
BEGIN
  CALL `clinvar_ingest.gkm_rcv_statement_build`(on_date, debug, TRUE);
END;
