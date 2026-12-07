# GKM for Rare Disease

A 20-minute (18-slide) introduction to the GA4GH Genomic Knowledge Model (GKM), the VRS, Cat-VRS and VA-Spec
standards on a shared core, for rare disease resource developers. It shows what each standard adds, then shows GKM
working at scale in ClinVar-GKM, with real examples: one small variant (HFE p.His63Asp, ClinVar variation 10) and
a set of 16p11.2 copy number deletions. It closes with other resources that use GKM, the GA4GH GKM Starter Kit,
first steps for adoption, and a proposed workshop on comparing external evidence (from the literature and CNV
datasets) with ClinVar.

!!! info "Presented to the ELIXIR Rare Disease Community — December 7, 2026"
    Prepared for the ELIXIR Rare Disease Community call, with members of the ELIXIR hCNV Community invited. The
    speaker notes (`S`) carry the narration and the sources for each slide.

<p>
  <a class="md-button md-button--primary"
     href="../../assets/presentations/gkm-for-rare-disease.html"
     target="_blank" rel="noopener">Open the presentation (fullscreen) ↗</a>
</p>

The deck is interactive — use the arrow keys to navigate. The preview below runs the same deck inline; open it
fullscreen (link above) for presenting.

<iframe src="../../assets/presentations/gkm-for-rare-disease.html"
        style="width:100%; height:520px; border:1px solid rgba(128,128,128,.25); border-radius:8px;"
        title="GKM for Rare Disease presentation"
        loading="lazy"></iframe>

## Keyboard shortcuts

The deck uses the GA4GH slide style, which has a white background only, so it has no dark theme.

| Key | Action |
| --- | --- |
| `→` · `Space` | Next slide |
| `←` | Previous slide |
| `Home` / `End` | First / last slide |
| `S` or `N` | Toggle speaker notes (over the slides) |
| `P` | Open the presenter view in a separate window |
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

1. **The problem** — one variant, many descriptions; evidence that is hard to match and compare
2. **GKM** — VRS, Cat-VRS, VA-Spec and GKM-Core, and how they separate the variant, the category and the claim;
   GKS is the GA4GH work stream that curates them
3. **VRS** — computed identifiers, using HFE p.His63Asp
4. **Copy number** — VRS copy number change with imprecise breakpoints, using a ClinVar 16p11.2 deletion, and
   the EFO terms for its copy change values
5. **Cat-VRS** — twelve ClinVar 16p11.2 deletions with twelve different VRS identifiers, and the category that
   groups them
6. **VA-Spec** — propositions, statements, community profiles and evidence lines
7. **One linked model** — how the three standards connect
8. **ClinVar-GKM** — what is published, how often and in what formats
9. **One variant end to end** — ClinVar variation 10, from ClinVar's overall call to its 46 submissions
10. **Query and join** — finding your variants in ClinVar by VRS identifier
11. **Explore clinvar-gkm.org** — links into this site for a short live tour: Quick Start, downloads, SQL in the
    browser, the VRS user story, variations and community profiles
12. **Beyond ClinVar** — other resources that use GKM, including the CIViC bundle
13. **The GKM Starter Kit** — the GA4GH entry point for GKM: data, tools and user stories
14. **Adoption** — four steps a resource can take one at a time
15. **A possible workshop** — comparing literature and CNV evidence with ClinVar
16. **For discussion: CNV aggregation** — ClinVar gives identically specified imprecise CNVs separate variation
    IDs; real examples where one VRS identifier spans several ClinVar variations, and a proposal to aggregate them
17. **Discussion** — three questions to start it

Counts are from the 2026-11-29 release.

!!! note "Source"
    A single self-contained HTML file:
    [`docs/assets/presentations/gkm-for-rare-disease.html`](https://github.com/clingen-data-model/clinvar-gkm/blob/main/docs/assets/presentations/gkm-for-rare-disease.html).
    It loads the Montserrat and JetBrains Mono fonts from Google Fonts and falls back to system fonts offline.
