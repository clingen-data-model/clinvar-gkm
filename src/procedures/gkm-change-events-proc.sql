-- ============================================================================
-- gkm_change_events — the line's change events (bundle section changeEvent, 1.3.0)
-- ============================================================================
-- Builds {S}.gkm_change_event: one row per added, updated, versioned or deleted record of the
-- scv, vcv and rcv sections, for every release of the version line so far.
--
--   id                STRING  -- the bundle key: '<release>/<section>/<key>' (a delete: the old key;
--                             -- versioned: the new key)
--   release           DATE    -- the release the event belongs to
--   baseline_release  DATE    -- the release it was computed against
--   section           STRING  -- 'scv' | 'vcv' | 'rcv'
--   event             STRING  -- 'added' | 'updated' | 'versioned' | 'deleted'
--   stable_id         STRING  -- the key without its version
--   key               STRING  -- added, updated, versioned
--   previous_key      STRING  -- updated (= key), versioned, deleted
--   version           INT64   -- added, updated, versioned
--   previous_version  INT64   -- updated, versioned, deleted
--
-- The record is every column but id; NULLs are dropped at export (export-gkm-dicts.sh), as for every
-- section.
--
-- Source: this release's gkm_change_log rows for gkm_dict_scv, gkm_dict_vcv and gkm_dict_rcv, so it
-- runs after gkm_change_log and before gkm_delta_build (which writes delta_gkm_change_event = this
-- release's rows). U -> updated. A D and an A in the same section with the same stable_id ->
-- one versioned event (it replaces both); any other A -> added, any other D -> deleted. More than one
-- A or more than one D for a section's stable_id is ambiguous and stops the proc (it is never guessed).
--
-- stable_id and version are derived exactly as track-history.py's
--   VERSION = re.compile(r"^(clinvar\.submission:)?((?:SCV|VCV|RCV)\d+)\.\d+");  VERSION.sub(r"\2", key)
-- does: the prefix, accession and '.<version>' at the start of the key are replaced by the accession,
-- and the rest of the key is kept ('clinvar.submission:SCV000024262.158' -> 'SCV000024262';
-- 'VCV000012582.70-G-PATH-CP' -> 'VCV000012582-G-PATH-CP'). version is that '.<version>' number. A key
-- with no version stops the proc.
--
-- Accumulated over the line: the table is the baseline release's table plus this release's events,
-- so a full bundle holds every event since the line's checkpoint. The table's description names the
-- line (LINE below). When the baseline has no gkm_change_event table, or one of another line, this
-- release is the line's checkpoint and the table is empty (its changes are against another line).
--
-- LINE is the version line this proc's code builds: v{major}/{major}.{minor} of SCHEMA_VERSION in
-- src/scripts/assemble-gkm-dicts.py. Change it with the schema's minor version, or a new line's
-- checkpoint will carry the previous line's events forward.
--
-- Baseline = nearest existing prior release (schema_on(prev_release_date)), as in gkm_change_log.
-- ============================================================================
CREATE OR REPLACE PROCEDURE `clinvar_ingest.gkm_change_events`(on_date DATE)
BEGIN
  DECLARE line STRING DEFAULT 'v1/1.3';
  DECLARE line_desc STRING;
  DECLARE base_schema STRING;
  DECLARE base_rel DATE;
  DECLARE in_line BOOL;
  DECLARE problems STRING;
  DECLARE q STRING;

  SET line_desc = FORMAT('ClinVar-GKM change events of line %s', line);

  FOR rec IN (SELECT s.schema_name, s.release_date, s.prev_release_date FROM `clinvar_ingest.schema_on`(on_date) AS s)
  DO
    SET base_schema = NULL;
    SET base_rel = NULL;
    SET in_line = FALSE;
    SET problems = NULL;

    IF rec.prev_release_date IS NOT NULL THEN
      SET (base_schema, base_rel) = (
        SELECT AS STRUCT s2.schema_name, s2.release_date
        FROM `clinvar_ingest.schema_on`(rec.prev_release_date) AS s2 LIMIT 1
      );
    END IF;

    -- In line: the baseline has a gkm_change_event table whose description names this line. (A
    -- pre-1.3 baseline has no such table; reading TABLE_OPTIONS never errors when it is missing.)
    IF base_schema IS NOT NULL THEN
      EXECUTE IMMEDIATE FORMAT("""
        SELECT COUNT(*) = 1 FROM `%s.INFORMATION_SCHEMA.TABLE_OPTIONS`
        WHERE table_name = 'gkm_change_event' AND option_name = 'description' AND option_value = '"%s"'
      """, base_schema, line_desc) INTO in_line;
    END IF;

    -- The change-log rows of the three statement sections, with stable_id and version.
    SET q = """
      WITH log AS (
        SELECT
          CASE table_name
            WHEN 'gkm_dict_scv' THEN 'scv' WHEN 'gkm_dict_vcv' THEN 'vcv' WHEN 'gkm_dict_rcv' THEN 'rcv'
          END AS section,
          change_type,
          pk,
          REGEXP_REPLACE(pk, r'^(clinvar\\.submission:)?((?:SCV|VCV|RCV)\\d+)\\.\\d+', r'\\2') AS stable_id,
          CAST(REGEXP_EXTRACT(pk, r'^(?:clinvar\\.submission:)?(?:SCV|VCV|RCV)\\d+\\.(\\d+)') AS INT64) AS version
        FROM `{S}.gkm_change_log`
        WHERE table_name IN ('gkm_dict_scv', 'gkm_dict_vcv', 'gkm_dict_rcv')
      )
    """;

    -- Stop on what can't be paired or versioned, before anything is written.
    IF in_line THEN
      SET q = REPLACE(q, '{S}', rec.schema_name);
      EXECUTE IMMEDIATE q || """
        SELECT STRING_AGG(problem, '; ' ORDER BY problem LIMIT 20)
        FROM (
          SELECT FORMAT('%s key %s has no version', section, pk) AS problem FROM log WHERE version IS NULL
          UNION ALL
          SELECT FORMAT('%s %s has %d added and %d deleted keys', section, stable_id,
                        COUNTIF(change_type = 'A'), COUNTIF(change_type = 'D'))
          FROM log WHERE change_type IN ('A', 'D')
          GROUP BY section, stable_id
          HAVING COUNTIF(change_type = 'A') > 1 OR COUNTIF(change_type = 'D') > 1
        )
      """ INTO problems;
      IF problems IS NOT NULL THEN
        RAISE USING MESSAGE = FORMAT('gkm_change_events %s: %s', rec.schema_name, problems);
      END IF;
    END IF;

    EXECUTE IMMEDIATE FORMAT("""
      CREATE OR REPLACE TABLE `%s.gkm_change_event` (
        id               STRING,
        release          DATE,
        baseline_release DATE,
        section          STRING,
        event            STRING,
        stable_id        STRING,
        key              STRING,
        previous_key     STRING,
        version          INT64,
        previous_version INT64
      ) OPTIONS (description = %T)
    """, rec.schema_name, line_desc);

    IF in_line THEN
      SET q = q || """
        , a AS (SELECT * FROM log WHERE change_type = 'A'),
        d AS (SELECT * FROM log WHERE change_type = 'D'),
        versioned AS (
          SELECT a.section, a.stable_id, a.pk AS key, d.pk AS previous_key, a.version, d.version AS previous_version
          FROM a JOIN d USING (section, stable_id)
        ),
        events AS (
          SELECT section, 'versioned' AS event, stable_id, key, previous_key, version, previous_version
          FROM versioned
          UNION ALL
          SELECT a.section, 'added', a.stable_id, a.pk, CAST(NULL AS STRING), a.version, CAST(NULL AS INT64)
          FROM a LEFT JOIN versioned v USING (section, stable_id) WHERE v.stable_id IS NULL
          UNION ALL
          SELECT d.section, 'deleted', d.stable_id, CAST(NULL AS STRING), d.pk, CAST(NULL AS INT64), d.version
          FROM d LEFT JOIN versioned v USING (section, stable_id) WHERE v.stable_id IS NULL
          UNION ALL
          SELECT section, 'updated', stable_id, pk, pk, version, version
          FROM log WHERE change_type = 'U'
        )
        SELECT
          FORMAT('%t/%s/%s', DATE '{CREL}', section, COALESCE(key, previous_key)) AS id,
          DATE '{CREL}' AS release, DATE '{BREL}' AS baseline_release,
          section, event, stable_id, key, previous_key, version, previous_version
        FROM events
        UNION ALL
        SELECT
          id, release, baseline_release, section, event, stable_id, key, previous_key, version, previous_version
        FROM `{BASE}.gkm_change_event`
        WHERE release < DATE '{CREL}'
      """;
      SET q = REPLACE(q, '{CREL}', CAST(rec.release_date AS STRING));
      SET q = REPLACE(q, '{BREL}', CAST(base_rel AS STRING));
      SET q = REPLACE(q, '{BASE}', base_schema);
      SET q = REPLACE(q, '{S}', rec.schema_name);
      EXECUTE IMMEDIATE FORMAT("""
        INSERT INTO `%s.gkm_change_event`
          (id, release, baseline_release, section, event, stable_id, key, previous_key, version, previous_version)
      """, rec.schema_name) || q;
    END IF;
  END FOR;
END;
