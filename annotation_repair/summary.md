# M1 annotation repair summary

Annotations were made from the frozen raw trace text, preceding conversation turns, and current tool arguments, scenario by scenario. A gold-blind semantic pass identified questions, reused facts, and checkable statements, and retained exact evidence text and source IDs. No scoring gold, databases, services, or external APIs were used. Raw traces were not modified.

The field ontology adds `catalog_product_found` to distinguish an agent's explicit catalog lookup statement from real-world stock (`in_stock`). `replacement_days` is also available for explicit replacement windows distinct from return windows. The reference evaluator ignores unrecognized claims unless they exist in the supplied scoring facts, so the original evaluator remains usable.

AI annotations remain candidates: `annotation_reviewed_by` is null and provenance records `human_reviewed: false`. Any ambiguous semantic slot is retained as null with an evidence trail and reason in the arm report; empty arrays are used only when review found no instance. `facts_used` remains string-valued for compatibility, with its support recorded in `fact_evidence`. Counts and changes against NB04 are in each arm's coverage and prior-candidate audit files.

The compatible scoring wrapper is `score_annotations.py`. It accepts scoring scenarios only as an external argument at the later scoring stage; this repair run did not load them.
