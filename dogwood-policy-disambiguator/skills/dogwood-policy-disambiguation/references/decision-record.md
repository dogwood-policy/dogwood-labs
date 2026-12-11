<!-- Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved. -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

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
    prompt_version: refund-fixture-v1
    question_sha256: server-returned-question-hash
    decision_receipt:
      version: 1
      key_id: server-key-id
      policy_id: finance-low-risk-refund
      input_policy_sha256: server-returned-input-hash
      output_policy_sha256: server-returned-output-hash
      question_sha256: server-returned-question-hash
      answer_sha256: server-returned-answer-hash
      signature: server-returned-signature
final_natural_language_policy: Users with the Finance role may issue refunds whose fraud-risk assessment is LOW.
unresolved: []
```

Do not hand-author the hash or receipt values shown above; copy the complete
`decision_record_entry` returned by the server. Record unresolved items
separately. Use `clarification` for a decision that settles candidate meaning
and `conflict_resolution` only for a decision that explicitly chooses how to
handle an interaction with existing policies. Preserve prior decisions when
repairing Dogwood or answering later questions. Send only the subset relevant
to the current policy to the MCP server.

Persist the exact question snapshot or a content hash beside each answer. The
MCP call itself must include the exact question object so the server can reject
candidate ids that were never presented to the user.

After `resolve_clarification`, append its `decision_record_entry` exactly as
returned. The entry includes a signed `decision_receipt` that binds the policy,
policy content, question, and answer. Never create or edit this receipt. A
missing, invalid, cross-policy, or stale receipt requires the user to
reconfirm the decision.

