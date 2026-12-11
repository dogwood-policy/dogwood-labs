<!-- Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved. -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Design and evaluation summary

**Updated:** October 30, 2026

## 1. What the MVP does

The MVP helps a coding agent convert a natural-language authorization
requirement into validated Dogwood without guessing user intent that could
change the authorization outcome.

The workflow is:

```text
Natural-language policy + schemas + existing policies
                         |
                         v
       Translatable / Ambiguous / Not Translatable
            |              |              |
            |              |              +--> Explain the unsupported input
            |              |                   or capability and stop
            |              |
            |              +--> MCP generates a bounded clarification question
            |                   -> user answers
            |                   -> MCP resolves the answer
            |                   -> reclassify
            |
            +--> Coding agent authors Dogwood
                 -> Dogwood CLI validates it
                 -> MCP analyzes interactions with existing policies
                 -> resolve a real conflict if necessary
                 -> validate and recheck
                 -> save the policy and decision record
```

The main responsibilities are intentionally separated:

| Component | Responsibility |
|---|---|
| Disambiguation skill | Tells the coding agent when to ask, stop, author, validate, or check conflicts |
| MCP server | Generates and resolves clarification and conflict questions |
| Dogwood authoring skill | Writes a Dogwood policy after the user has clarified any ambiguity |
| Dogwood CLI | Checks syntax, types, schemas, events, and providers |
| Coding agent | Runs the workflow, relays questions, edits files, and preserves decisions |

The MCP server does not write the final Dogwood policy. User-facing questions
come from the MCP server; final policy authoring remains the coding agent's
responsibility.

## 2. How each component is evaluated

| Component | Evaluation data | Primary evaluation |
|---|---|---|
| Three-class routing | 300 reviewed development examples | Overall and per-class accuracy, recall, FPR, and F1 |
| Clarification generation | 100 ambiguous policies across action, quantity, temporal-event, and temporal-correlation ambiguity | Structured success, question generation, candidate coverage, editable suggestions, and two intent judges |
| Clarification resolution | The 30-case multi-turn development benchmark with reviewed simulated user answers | Question binding, answer resolution, next action, reclassification, and turn progression |
| Conflict analysis | 120 hard synthetic cases | Status accuracy, conflict precision/recall/F1, false-positive rate, and affected-policy IDs |
| Multi-turn orchestration | 30 human-reviewed development cases | Correct route, clarification, authoring, validation, conflict handling, final recheck, and expected turns |
| Real coding-agent E2E | 30 ambiguous policy requests: 10 clarification-only, 10 existing-no-conflict, and 10 clarification-then-conflict | Complete workflow success, component-level failures, and latency |

The evaluation datasets, raw model transcripts, and development-only runners
are not included in this runtime package. The aggregate results below come
from reviewed development and regression datasets. Final quality claims
require a new test set built from different policy families and not used
during development.

## 3. Current component performance

### Routing

Classification rubric v9 was evaluated on 300 reviewed examples.

| Scope | Accuracy | Recall | FPR | F1 |
|---|---:|---:|---:|---:|
| Overall | 81.0% | 81.4% | 9.6% | 80.5% |
| Ambiguous | 83.3% | 58.3% | 3.6% | 70.6% |
| Not Translatable | 93.0% | 94.5% | 7.7% | 89.1% |
| Translatable | 85.7% | 91.5% | 17.5% | 81.9% |

The main routing weakness is recall for ambiguous policies, especially
temporal-event and temporal-correlation ambiguity.

### Clarification generation

Clarification prompt v11 was evaluated on 100 ambiguous policies.

| Metric | Result |
|---|---:|
| Valid structured questions | 100 / 100 |
| Cases with at least one candidate matching the original unambiguous policy | 89.0% |
| Candidates consistent with the ambiguous policy given to the system | 92.9% |
| Cases with all candidates consistent with the ambiguous policy | 88.0% |
| Cases with at least one candidate consistent with the ambiguous policy | 99.0% |
| Ambiguous quantity cases with editable number suggestions | 25 / 25 |
| Average time per case | 11.57 s |

The 89.0% result uses the original unambiguous policy from which each test case
was created. The other candidate-quality results check the candidates directly against
the ambiguous policy given to the system, so they also accept other reasonable
interpretations.

The main weakness is action clarification: some questions do not include every
reasonable action the user may have intended. Quantity clarification is
currently the strongest category.

### Conflict analysis

The conflict-analysis design was evaluated on 120 difficult cases. These include
conflicts without obvious exception wording, non-conflicts containing
exception-like wording, and cases involving multiple existing policies.

| Metric | Result |
|---|---:|
| Cases | 120 |
| Conflict status accuracy | 99.2% |
| Conflict F1 | 99.2% |
| No-conflict false-positive rate | 0.0% |
| Affected-policy ID exact match | 98.3% |

The current conflict benchmark is synthetic development evidence. A new test
set reviewed by people, including genuine `indeterminate` cases, is still
needed.

### Multi-turn pipeline evaluation using reviewed inputs

This evaluation uses reviewed user answers and reviewed Dogwood policies
instead of asking a coding agent to produce them. It measures whether the MCP
server correctly completes clarification, conflict analysis, and any required
follow-up without including errors from Dogwood policy authoring.

| Metric | Result |
|---|---:|
| Workflow success | 25 / 30 (83.3%) |
| Initial routing accuracy | 83.3% |
| Downstream workflow success after an `Ambiguous` route | 100.0% |
| Unnecessary follow-up rate | 0.0% |

All five failures were initial routing misses. Every case that reached the
clarification workflow completed its downstream stages.

## 4. Real end-to-end results for coding agents

We tested Claude Code, Codex CLI, and Kiro CLI separately on 30 ambiguous
policy requests: 10 required only one clarification, 10 required a check
against existing policies but had no conflict, and 10 required a second user
question to resolve a conflict.
The coding agent passed a case only when it asked the required clarification
questions, used the answers to create a valid Dogwood policy with the intended
meaning, checked the new policy against existing policies, handled any
conflict, and finished after the correct number of user turns.

| Metric | Claude Code | Codex CLI | Kiro CLI |
|---|---:|---:|---:|
| First clarification question generated | 100.0% | 100.0% | 100.0% |
| Valid Dogwood policies | 96.7% | 83.3% | 96.7% |
| Valid Dogwood policies matching the clarified request | 89.7% | 92.0% | 93.1% |
| Conflict detection accuracy | 96.7% | 83.3% | 96.7% |
| Correct follow-up behavior | 96.7% | 90.0% | 96.7% |
| **Complete workflow success** | **80.0%** | **76.7%** | **80.0%** |
| Mean latency per case | 365.88 s | 230.84 s | 203.00 s |

For policies that passed Dogwood validation, an LLM judge compared the
generated policy with the clarified request, the reviewed reference policy,
and the schema. The scores were 26/29 for Claude Code, 23/25 for Codex CLI,
and 27/29 for Kiro CLI.

All three agents used both skills in all 30 cases. Kiro was fastest, Claude
Code and Kiro tied on complete workflow success, and Kiro produced the highest
rate of valid policies matching the clarified request.

The failed cases are not all agent-quality failures:

- some completed a valid, intent-aligned policy but failed a strict relay,
  snapshot, or decision-record check;
- some agents safely identified an additional real ambiguity that the
  benchmark expected them to ignore;
- one live clarification candidate used `response` events while its hidden
  reference used `request` events; and
- the remaining failures were genuine authoring mistakes such as incorrect
  Boolean logic, an unsupported condition, an overly broad principal scope, or
  the wrong temporal event kind.

The reported 80.0%, 76.7%, and 80.0% scores use the original benchmark rules.
The inconsistent cases should be corrected before a final test on new data.

## 5. Bottom line

The MVP has strong structured clarification and conflict-analysis behavior,
and real coding agents can complete the full multi-turn workflow on roughly
four out of five current development cases. The highest-priority remaining
work is:

1. improve ambiguous-policy routing, especially temporal ambiguity;
2. correct and freeze the identified multi-turn benchmark inconsistencies;
3. reduce coding-agent authoring mistakes around Boolean logic and temporal
   event selection; and
4. run the frozen system once on a new test set built from different policy
   families.
