# M1 scenario coverage from locked Test

Test: 120 dialogues / 39 customers. Eligible unique-phone multi-session customers: 35.

Candidates: 25 customer-disjoint scenarios; 5 additional annotated hard cases; 16 cross-channel. Call counts: {"2": 4, "3": 21}.

## Review gaps

- persona_needs_review: 25
- calls_missing_success_if: 71
- calls_missing_ground_truth: 71
- calls_missing_carry_over: 71
- calls_missing_must_not_ask: 71
- calls_missing_replay_review: 71

No scenario is frozen. Customer turns are copied from Test; candidate facts are unverified suggestions. Review replay, policy/catalog at call date, all BTC labels and gold independently before running freeze_scenarios. The 39 Test customers cannot supply 40 customer-disjoint M2 scenarios.
