# Dataset cleaning

Source: `303` dialogues. Kept: `303`; exact copies removed: `0`; quarantined: `0`.

Quarantine contains unresolved duplicate scenario-session keys, identity or date conflicts, and invalid records. Inspect `data/processed/quarantined_records.json` before any manual resolution. Raw utterances were not edited.

## Decisions by record


The remaining 303 records were kept without text edits. Session numbers are scoped to `scenario_ref`; repeated numbers across separate scenario trajectories are retained. No transcript text was edited.
