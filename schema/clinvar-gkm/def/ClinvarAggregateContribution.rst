.. admonition:: Trial Use
    :class: note

    May change in future releases. See |maturity-model|.

**Computational Definition**

A Contribution on a ClinVar VCV or RCV record: when ClinVar created, updated or last evaluated the record, with the date. No contributor, id, name, description, aliases or extensions.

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
   *  - type
      -
      - string
      - 1..1
      - MUST be "Contribution".
   *  - activityType
      -
      - string
      - 1..1
      - What happened to the record on the date: ClinVar created it, last updated it, or its classification was last evaluated.
   *  - date
      -
      - :ref:`datetime`
      - 1..1
      - When the contributing activity was completed.

**Composes:** :ref:`Contribution`

**Used in:** :ref:`ClinvarAggregateStatementProperties`, :ref:`ClinvarRcvStatement`
