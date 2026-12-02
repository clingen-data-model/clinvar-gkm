# Monthly Full Bundles

Links: [Weekly Full Bundles](weekly-full.md) · [Weekly Deltas](weekly-deltas.md) · [Parquet Files](parquet.md) · [How Releases Work](release-model.md)

Older release lines (1.2.0, 1.1.x, 1.0.1) are on [Previous Releases](previous-releases.md).

The official monthly full bundle is a gzip-compressed JSON file containing every variation, statement, proposition, condition, and supporting reference record for a release. It lines up with ClinVar's monthly `ClinVarVCVRelease_YYYY-MM`: `clinvar-gkm_YYYY-MM` is built from the newest weekly release **before** ClinVar's monthly cut, and the line's `index.json` names that release as the monthly's `source_release`. For example, the `2026-11` monthly has `source_release` `2026-10-31`. From 1.3.0 the file says so itself: a monthly is a copy of the weekly full of its `source_release`, so its root has `"release"` set to that date and `"kind": "full"`, never its month label ([Bundle Root](../output-reference/overview.md#bundle-root)).

`clinvar-gkm_00-latest.json.gz` is a stable URL for the newest monthly. Monthlies are kept for good: at the end of each year they move to `archive/YYYY/` ([Directory Structure](release-model.md#directory-structure), [Month and Year Rollover](release-model.md#month-and-year-rollover)). Monthlies and deltas are the durable record: every past week can be rebuilt from them ([Rebuild a past week](weekly-deltas.md#rebuild-a-past-week)).

The 1.3 line starts with one **checkpoint monthly**, the first 1.3.0 full (`2026-11`, the same checkpoint as 1.2: the 2026-10-31 release rebuilt with 1.3.0), and adds a monthly for every ClinVar monthly after it. The monthlies before it stay in the frozen lines, unchanged: `2026-07` to `2026-10` (schema 1.1.0) in `v1/1.1/`, and 1.2's own `2026-11` (schema 1.2.0) in `v1/1.3/`; see [Version Lines](release-model.md#version-lines).

<div class="r2-browser" data-r2-type="monthly"></div>

!!! note "Prerequisites"
    - The curl recipe needs **curl**, and **`sha256sum`** (Linux, recent macOS) or **`shasum -a 256`** (any macOS) to check the download.
    - The Python recipe uses **Python 3** and only the standard library (tested with 3.14). New to Python? Install it from [python.org/downloads](https://www.python.org/downloads/) or your OS package manager.
    - **Disk.** A monthly full is about 4.9 GB compressed and 68.5 GB decompressed; each recipe shows two downloads of the same bytes (the stable URL and the dated one), so run the one you need. Read it streamed (`gunzip -c`) rather than decompressing it to disk; see [Count records in a full bundle](download.md#count-records-in-a-full-bundle).

??? example "Download a monthly full with curl"
    ```bash
    # Newest official monthly full (stable URL)
    curl -fO https://data.clinvar-gkm.org/v1/1.3/clinvar-gkm_00-latest.json.gz

    # Or a specific month of the current year, with its checksum
    curl -fO https://data.clinvar-gkm.org/v1/1.3/clinvar-gkm_2026-11.json.gz
    curl -fO https://data.clinvar-gkm.org/v1/1.3/clinvar-gkm_2026-11.json.gz.sha256
    sha256sum -c clinvar-gkm_2026-11.json.gz.sha256      # macOS: shasum -a 256 -c

    # Decompress, only if you need the plain file: it is 68.5 GB, and gunzip -c streams it instead
    gunzip clinvar-gkm_00-latest.json.gz
    ```

??? example "Download a monthly full with Python"
    ```python
    import urllib.request

    BASE = "https://data.clinvar-gkm.org/v1/1.3"

    # Download the newest official monthly full bundle
    urllib.request.urlretrieve(
        f"{BASE}/clinvar-gkm_00-latest.json.gz",
        "clinvar-gkm_00-latest.json.gz"
    )

    # Download a specific monthly of the current year
    urllib.request.urlretrieve(
        f"{BASE}/clinvar-gkm_2026-11.json.gz",
        "clinvar-gkm_2026-11.json.gz"
    )

    # A prior year's monthly is under archive/YYYY/. 2026's monthlies move there when the first
    # release of 2027 is published; from then on, 2026-11 is at
    #     f"{BASE}/archive/2026/clinvar-gkm_2026-11.json.gz"
    ```

!!! tip "Validate a downloaded bundle"
    Every JSON bundle conforms to the [ClinVar-GKM bundle schema](../output-reference/overview.md#bundle-schema)
    (JSON Schema Draft 2020-12) — the same schema covers the monthly full, weekly deltas, and sub-bundle
    extracts. Every published bundle passes strict validation against it before release; see
    [Release Validation](../reference/release-validation.md). The
    [GKM Toolkit](https://ga4gh.github.io/gkm-starter-kit/latest/tools/gkm-toolkit/) validates a downloaded
    bundle the same way, given the ClinVar-GKM schemas; see
    [Validate a bundle](../working-in-python.md#validate-a-bundle).
