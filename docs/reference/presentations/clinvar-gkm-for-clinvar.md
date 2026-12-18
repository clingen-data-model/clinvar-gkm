# ClinVar in GKM

A 30-minute (23-slide) technical presentation for the **NCBI ClinVar technical team**: about 20 minutes of slides
and time for discussion. It shows how ClinVar-GKM turns each ClinVar XML release into GKM, and how carefully it
handles ClinVar's data. It then goes deeper into the VA-Spec **Statement**, **Proposition** and **Evidence Line**,
and maps ClinVar's SCVs, VCVs and RCVs to proposition types and aggregation layers, with counts. It closes with
delivery (bundle, Parquet and weekly deltas), the groups producing or using GKM data, SVCv4 as a GKM profile, and
possible next steps.

!!! info "Presented to the NCBI ClinVar technical team — December 18, 2026"
    The speaker notes (`S`) carry the narration. The **{ }** buttons open real records from the 2026-12-15
    release in bundle form; the counts on the slides are from the same release.

<p>
  <a class="md-button md-button--primary"
     href="../../assets/presentations/clinvar-gkm-for-clinvar.html"
     target="_blank" rel="noopener">Open the presentation (fullscreen) ↗</a>
</p>

The deck is interactive — use the arrow keys to navigate. The preview below runs the same deck inline; open it
fullscreen (link above) for presenting.

<iframe src="../../assets/presentations/clinvar-gkm-for-clinvar.html"
        style="width:100%; height:520px; border:1px solid rgba(128,128,128,.25); border-radius:8px;"
        title="ClinVar in GKM presentation"
        loading="lazy"></iframe>

## Keyboard shortcuts

The deck uses ClinGen's colours on a white background only, so it has no dark theme.

| Key | Action |
| --- | --- |
| `→` · `Space` | Next slide |
| `←` | Previous slide |
| `Home` / `End` | First / last slide |
| `S` or `N` | Toggle speaker notes (over the slides) |
| `P` | Open the presenter view in a separate window |
| `E` | Open the current slide's first example; `Esc` closes it |
| `F` | Toggle fullscreen |
| `?` | Show / hide the shortcut help |

## Presenting with two screens

The presenter view is a separate window with the current slide's speaker notes, the title of the next slide and a
clock. It follows the deck, so the notes never cover the slides, even in fullscreen.

1. Open the presentation and press `P` (or the `▤` button). Allow pop-ups for the site if the browser asks.
2. Move the presenter view to your own screen, and the deck window to the shared screen.
3. Click the deck and press `F` for fullscreen. Open the presenter view first: some browsers leave fullscreen
   when a new window opens.
4. Advance from either window: the arrow keys and the presenter view's ‹ Prev and Next › buttons move both.
   **Reset clock** restarts the timer when you begin.

## What it covers

1. **Why we're here** — accurate, consistent, together: what we'd like to learn from the ClinVar team
2. **The pipeline** — every ClinVar XML release triggers a ClinVar-GKM release, gated before publishing
3. **The ingest model** — the 18-table ERD, kept for every release and used by ClinGen for years
4. **Complete and unchanged** — every SCV carried, values traced, what is not converted yet
5. **Rebuilding ClinVar's aggregates** — how recomputing them taught us the rules, and the issues reported back
6. **GKM** — VRS, Cat-VRS and VA-Spec on GKM-Core
7. **Statement**, **Proposition** and **Evidence Line** — each with a real ClinVar record
8. **Proposition types** — standard and ClinVar custom types, with SCV counts
9. **Review status** — ranked submission levels, and what aggregates together
10. **Aggregation layers** — classification, priority and aggregate contribution, for VCVs and RCVs
11. **Medical significance** — the P/LP, VUS and B/LB groups and the conflict rule
12. **One variant end to end** — the ClinVar page and the statements behind it
13. **Extensions** and **versioned schemas** — ClinVar's own data, and the producer's published definitions
14. **Delivery** — the bundle, Parquet, weekly deltas and the deletion manifest
15. **Open process** — the website, the 1.3 scope and the community-driven roadmap
16. **Who produces or uses GKM** — an approximate list
17. **SVCv4 as a GKM profile** — coded criteria, scores and evidence
18. **Next steps and discussion** — four steps, from small to large, and three questions

!!! note "Source"
    A single HTML file:
    [`docs/assets/presentations/clinvar-gkm-for-clinvar.html`](https://github.com/clingen-data-model/clinvar-gkm/blob/main/docs/assets/presentations/clinvar-gkm-for-clinvar.html).
    It uses system fonts and has no external dependencies. It loads the ClinGen logo and the
    [ingest ERD](../../pipeline/index.md) from this site, so open it from the site (or a local build) for those to
    show.
