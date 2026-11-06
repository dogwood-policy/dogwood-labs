# Decision record

Keep state on the client so every MCP request is independently reproducible.
Save JSON or YAML beside the generated policy when repository conventions allow
it.

Minimum shape:

```yaml
version: 1
policy_id: finance-low-risk-refund
original_natural_language_policy: Users with the Finance role may issue low-risk refunds.
classifications:
  - label: Ambiguous
    rationale: low-risk maps to amount and fraud-risk schema fields
decisions:
  - question_id: meaning-of-low-risk
    decision_kind: clarification
    selected_candidate_id: fraud-risk
    normalized_meaning: context.input.fraud_risk == LOW
    prompt_version: refund-fixture-v1
  - question_id: refund-amount-limit
    decision_kind: clarification
    selected_candidate_id: amount-threshold
    edited_values:
      - name: refund_amount_limit
        value: "750"
        unit: USD
    normalized_meaning: context.input.amount <= 750
    prompt_version: resolution-v3
final_natural_language_policy: Users with the Finance role may issue refunds whose fraud-risk assessment is LOW.
unresolved: []
```

Record question ids, `decision_kind`, selected candidates, structured value
edits or custom answers, normalized meaning, prompt version, and unresolved
items. Use `clarification` for a decision that settles candidate meaning and
`conflict_resolution` only for a decision that explicitly chooses how to
handle an interaction with existing policies. Preserve prior decisions when
repairing Dogwood or answering later questions. Send only the subset relevant
to the current policy to the MCP server.

Persist the exact question snapshot or a content hash beside each answer. The
MCP call itself must include the exact question object so the server can reject
candidate ids that were never presented to the user.

