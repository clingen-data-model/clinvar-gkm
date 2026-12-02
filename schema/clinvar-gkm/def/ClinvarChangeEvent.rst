.. admonition:: Trial Use
    :class: note

    May change in future releases. See |maturity-model|.

**Computational Definition**

A change to a record of the scv, vcv or rcv section between a release and its baseline release. A version bump (a record deleted and one added in the same section with the same stable id) is one 'versioned' event, not a delete and an add. The keys are bundle keys as plain strings, not '#/' pointers: a deleted key does not resolve. Its key in the changeEvent section is '<release>/<section>/<key>', with the old key for a delete.

**Information Model**


.. list-table::
   :class: clean-wrap
   :header-rows: 1
   :align: left
   :widths: auto

   *  - Field
      - Flags
      - Type
      - Limits
      - Description
   *  - release
      -
      - string
      - 1..1
      - The release (YYYY-MM-DD) that made the change.
   *  - baseline_release
      -
      - string
      - 1..1
      - The release (YYYY-MM-DD) the change is against.
   *  - section
      -
      - string
      - 1..1
      - The bundle section of the changed record.
   *  - event
      -
      - string
      - 1..1
      - What changed: a record added, a record updated in place (same key), a record replaced by a new version of itself, or a record deleted.
   *  - stable_id
      -
      - string
      - 1..1
      - The record's accession without its version or namespace, the rest of the key kept (e.g. 'SCV000024262' for 'clinvar.submission:SCV000024262.158').
   *  - key
      -
      - string
      - 0..1
      - The record's key in this release. Absent for a delete.
   *  - previous_key
      -
      - string
      - 0..1
      - The record's key in the baseline release (the same as key for an update). Absent for an add.
   *  - version
      -
      - integer
      - 0..1
      - The version in key. Absent for a delete.
   *  - previous_version
      -
      - integer
      - 0..1
      - The version in previous_key. Absent for an add.

**Additional Constraints**

.. list-table::
   :class: clean-wrap
   :header-rows: 1
   :align: left
   :widths: auto

   *  - If property...
      - has value...
      - then property...
      - must...
   *  - *event*
      - **added**
      - *previous_key*
      - not be provided
   *  - *event*
      - **added**
      - *previous_version*
      - not be provided
   *  - *event*
      - **added**
      - *key*
      - be provided
   *  - *event*
      - **added**
      - *version*
      - be provided
   *  - *event*
      - one of: **updated**, **versioned**
      - *key*
      - be provided
   *  - *event*
      - one of: **updated**, **versioned**
      - *previous_key*
      - be provided
   *  - *event*
      - one of: **updated**, **versioned**
      - *version*
      - be provided
   *  - *event*
      - one of: **updated**, **versioned**
      - *previous_version*
      - be provided
   *  - *event*
      - **deleted**
      - *key*
      - not be provided
   *  - *event*
      - **deleted**
      - *version*
      - not be provided
   *  - *event*
      - **deleted**
      - *previous_key*
      - be provided
   *  - *event*
      - **deleted**
      - *previous_version*
      - be provided
