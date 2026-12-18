# ClinVar-GKM for the NCBI ClinVar team: presentation design

Date: 2026-12-17. Status: first version built for the presenter's review.

## Intent

A 30-minute technical reveal for the NCBI ClinVar technical team (the producers of the ClinVar XML): about 20
minutes of slides, leaving room for discussion. It does not explain ClinVar to them. It must:

1. Earn trust that ClinVar-GKM handles their data accurately: the XML triggers every release, the 18-table
   ingest model (ERD) has years of ClinGen use, all SCVs are carried unmodified, and the aggregation is rebuilt and
   checked (issues found go to the ClinVar help desk).
2. Teach the GKM Statement → Proposition → EvidenceLine structure in some depth, with real ClinVar excerpts on the
   slide or behind a "see example" popup.
3. Show how SCVs, VCVs and RCVs map to proposition types and aggregation layers, with counts from a recent
   release (germline / somatic, review status as a ranked level, medical-significance groups).
4. Show delivery: bundle (sections, keys, pointers, normalization, schema), Parquet, weekly deltas + deletion
   manifest, the docs site, the 1.3 scope and the community-driven roadmap.
5. Show momentum (a helper slide of GKM producers/consumers, marked approximate) and the SVCv4-as-GKM-profile plan.
6. Close with a laddered ask: link → validate jointly → co-design SVCv4 → NCBI produces it.

Goal: the team finds it compelling enough to promote, and one day produce or provide it themselves.

## Non-goals / anti-goals

- No ClinVar basics. No claims we cannot back (e.g. a P/LP-vs-VUS-vs-B/LB *grouping layer* does not exist; those
  groups appear only in the conflict rule, and the deck says so).
- No GA4GH branding: this is ClinGen presenting ClinVar-GKM.

## Approaches considered

1. **Hand-built HTML on the rare disease deck's engine** (chosen by the presenter). Keeps speaker notes, the
   two-screen presenter view and the fixed 1920×1080 stage; adds a "see example" popup component.
2. Slides artifact + `export-slides-deck.py` (strict profiles route): faster layout edits, but no presenter view,
   and popups / the inline ERD fight the export.
3. The primer deck's engine: hover chips, but no presenter view and least maintained.

## Calls made (presenter may change)

- ClinGen brand palette (navy `#19448d`, primary `#166894`, teal `#0fadb0`) from the strict profiles deck, light
  only, system font stack, ClinGen logo referenced from `docs/assets/images/clingen-logo.svg`.
- Counts and excerpts from the **2026-12-15** release Parquet (`~/clinvar-gkm-data/1.3/2026-12-15/`), shown in
  bundle JSON form (what implementers receive). Excerpts are trimmed; trims are marked.
- The ERD is embedded via `../diagrams/clinvar-ingest-erd.html` (same-origin iframe forced to the light theme),
  scaled on the slide, full size in a popup.
- Presented 2026-12-18. Adoption slide labelled "approximate".
- Docs page `docs/reference/presentations/clinvar-gkm-for-clinvar.md` + a row in the presentations index.

## Outline (23 slides)

1. Cover · 2. Why we're here · 3. Every ClinVar XML release triggers a ClinVar-GKM release · 4. clinvar-ingest: 18
relational tables (ERD) · 5. Everything carried, nothing changed · 6. We rebuild ClinVar's aggregation and check it ·
7. GKM separates the variant, the category and the claim · 8. Statement · 9. Proposition · 10. Evidence Line ·
11. Proposition types with counts · 12. Review status → ranked submission level · 13. VCV/RCV aggregation layers ·
14. Medical-significance groups and the conflict rule · 15. One variant end to end · 16. Extensions · 17. Producer
versioned schemas · 18. The bundle · 19. Parquet + weekly deltas · 20. Open process, 1.3 scope, roadmap, new
release lines · 21. Who produces / uses GKM (approximate) · 22. SVCv4 as a GKM profile · 23. Next steps +
discussion.
