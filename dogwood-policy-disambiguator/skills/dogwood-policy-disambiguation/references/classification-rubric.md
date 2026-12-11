<!-- Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved. -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Classification rubric

Apply this rubric before policy authoring and after every clarified revision.

Use these product-level capability facts during classification:

- ordinary Cedar conditions can use type-compatible operations over declared
  principal, action, resource, context, entity, record, set, and literal data;
- Dogwood supports bounded past-event matching, ordering, negation, field and
  current-request pins, and principal/resource pins over declared event kinds;
- the default temporal macros are `count_within`, `sum_within`,
  `count_distinct_within`, and `bind`; and
- a declared provider may be called with any type-compatible schema expression
  without separate action-to-provider wiring.

Do not infer undeclared fields, providers, event kinds, external lookups,
unbounded/future history, or arbitrary host-application computation.

Apply these concrete capability boundaries:

- Datetimes support fixed literals, ordered comparison, `.offset()`,
  `.durationSince()`, `.toDate()`, and `.toTime()`. `.toTime()` supports
  recurring system-clock daily windows, including cross-midnight windows
  expressed with an after-start OR before-end comparison. Datetimes do not
  provide weekday, month, day-of-month, named-timezone,
  daylight-saving-time, recurring-holiday, or general calendar operations
  unless a supplied macro or schema explicitly adds one.
- Sets support `.isEmpty()`, `.contains()`, `.containsAll()`, and
  `.containsAny()`, but no cardinality method such as `.size()`, `.length()`,
  or `.count()`.
- Strings support equality and `like` wildcard matching. Entity tags support
  `.hasTag()` and `.getTag()`. An entity declared with `tags String` supports
  named string-tag checks even when the tag name is not a fixed entity field.
- A provider exposes only its declared invocation and `availableMethods`.
  A provider's `count()` method does not create a cardinality method on a set
  returned by `categories()` and must not be assumed to count distinct
  categories without an explicit semantic contract.
- Provider arguments must match their declared types. Do not invent record
  flattening, implicit string conversion, set union, iteration, or automatic
  collection of heterogeneous fields. An explicit set of compatible scalar
  string fields may be passed to a `Set<String>` argument.
- A declared provider `count()` method with an integer result represents the
  total detections from that provider invocation. It supports a total detection
  threshold over the supplied values, but not a distinct-category threshold.
  For a provider accepting string sets, “across all fields” selects all
  declared, type-compatible scalar string fields of the governed request;
  explicitly constructing those argument sets is an authoring step. This does
  not permit converting non-string fields or flattening nested records.

## Translatable

Use `Translatable` when the requirement has one material enforcement meaning:

- effect, principal, action, resource, and conditions are sufficiently clear;
- referenced actions, fields, values, events, and providers exist in the
  supplied schemas;
- Dogwood can express the requested behavior; and
- remaining wording differences would not change an authorization decision.

Require positive evidence for both a unique enforcement meaning and the
capabilities needed to implement it. The existence of a plausible schema field,
action, or event does not prove that the user selected it from other reasonable
interpretations.

Do not treat equivalent Dogwood encodings as different user intents. Choosing a
schema field, principal pin, temporal operator, standard macro, or compatible
provider call is an authoring decision when the policy semantics and supplied
service model already determine one business rule.

## Ambiguous

Use `Ambiguous` when at least two plausible interpretations:

- are consistent with the wording and supplied context;
- could authorize different requests or event histories; and
- can be distinguished by a bounded user question.

Common cases include vague quantities, multiple matching actions, unspecified
temporal anchor events, and unclear correlation between current and historical
events.

A missing threshold, count, duration, prefix, or other literal is
`Ambiguous` when the field, comparison, and remaining policy are expressible
and one bounded user answer can supply the value. The schema is not expected
to contain the business threshold.

Do not classify harmless paraphrases as ambiguity.

Do not silently choose the most natural interpretation. Before classifying a
policy as translatable, perform a counterfactual check for any other reasonable
schema-grounded interpretation that would change authorization. This check is
open-ended and must not be limited to a known ambiguity taxonomy.

Independently check action scope. First separate the current governed operation
from actions or events mentioned only in prerequisites, history, comparisons,
exceptions, or conditions. Identify the business-language target phrase and
its directly attached modifiers, enumerate the materially distinct declared
actions that reasonably match that phrase, and determine whether the wording
selects one, all, or a particular subset.

Resolve this semantic action scope before checking predicate fields. Field
compatibility is an implementation eligibility check, not evidence that the
user intended the action that most conveniently exposes those fields. A
condition or historical event does not identify the current governed action
merely because it mentions fields available on one candidate. When different
semantic mappings change which requests are authorized, classify the policy as
`Ambiguous` unless the wording explicitly settles the boundary. Do not pick the
closest action, expand an umbrella phrase to every matching action, or infer a
convenient subset.

Before returning `Translatable`, substitute every other declared action that
reasonably fits the target phrase as the governed operation while preserving
the business condition. If another reading is plausible and materially changes
authorization, classify the policy as `Ambiguous`. Do not discard it solely
because it would use different action-specific fields or offers a less
convenient schema mapping.

Represent the result of this check as one of four action-scope states:

- `single_action`: the wording uniquely selects one declared action;
- `explicit_action_set`: the wording explicitly selects one complete set of
  actions;
- `multiple_plausible`: multiple action scopes remain reasonable; or
- `no_schema_match`: no declared action reasonably matches.

A broad plural or umbrella phrase is not an `explicit_action_set` merely
because several actions expose the same predicate field. `Translatable`
requires a settled `single_action` or `explicit_action_set` scope.

An umbrella phrase is not `no_schema_match` merely because no declared action
has that literal name. When two or more declared actions are credible business
meanings, use `multiple_plausible` and classify the policy as `Ambiguous`.

For history-dependent policies, independently verify the event occurrence or
outcome, current-to-history correlation, aggregation scope, temporal order,
window, and success/failure meaning. A compatible field is only a possible
correlation key until the policy or prior decisions select it.

Apply ordinary language consistently. Invocation words normally select an
invocation event; completion/success words select a result event and its stated
result; failure words select the declared failure representation; “within the
past” is anchored at the current decision; and “the same user” normally maps to
the event actor/principal.

Business milestone words such as “conducted,” “reviewed,” “reported,”
“finalized,” “taken,” or “assessed” may map to more than one declared action or
outcome. Enumerate credible schema-grounded milestones before selecting one.
If two readings authorize different histories, classify the policy as
`Ambiguous`; use `Not Translatable` only when no credible declared event can
implement a bounded reading.

An event word settles only the event role or outcome it denotes. It does not
also settle correlation, action scope, aggregation scope, or which business
entity the history belongs to. For every history-dependent condition,
independently identify:

1. the current and historical actions;
2. the real-world actor, resource, transaction, case, document, session, or
   other subject involved;
3. how each historical subject relates to the current request;
4. whether any aggregation is per actor, per resource/entity, per session, or
   global; and
5. the event outcome, correlation, aggregation scope, temporal order, and
   window.

Treat correlation as a user-intent constraint, not a schema-completion task.
Shared fields prove only that a correlation can be encoded; they do not prove
that the user requested it. Do not add a same-actor, same-entity, same-resource,
same-request, or same-session requirement merely because:

- the current and historical actions expose the same identifier;
- the event schema supplies actor, resource, request, or session pins;
- one correlation key is the only technically available key;
- the actions appear in the same workflow; or
- the correlation seems safer or more useful.

For every correlation used in a `Translatable` interpretation, identify policy
words that establish it. Phrases such as “the same X”, “that X”, “this
request”, or “for the current X” may establish the relationship. A bare
statement that an earlier event occurred does not establish that it involved
the current actor or business entity.

When the policy explicitly establishes “the same X” and one clear schema
representation exists on both sides, selecting the matching fields is an
authoring decision. Check each dimension independently: text establishing the
same transaction does not also establish the same actor. If an unstated
correlation and the corresponding uncorrelated reading authorize different
histories, classify the policy as `Ambiguous` and name the missing relationship.
Do not ask the user to choose among equivalent technical encodings.

## Not Translatable

Use `Not Translatable` when a required schema element or Dogwood capability is
absent, the text does not define enforceable behavior, or bounded clarification
cannot recover the missing information.

A user-supplied literal or a bounded choice among credible declared actions or
events is recoverable ambiguity, not a missing schema capability.

Validation failure alone does not establish ambiguity. First distinguish a
mechanical authoring error from missing schema support or unsettled intent.

Do not assume capabilities solely from general programming knowledge or
surrounding application code. Evaluate required behavior against the
product-level capability facts above and the supplied schemas, providers,
event model, and macros. If a required capability is outside both and
clarification cannot supply it, classify the policy as `Not Translatable`.

## Decision order

1. Identify all enforcement-relevant elements and dimensions.
2. Verify that the target wording determines the current action or complete
   action set before using predicate fields to prove implementation support.
3. Check referenced schema elements.
4. Resolve formalization choices using documented Dogwood semantics.
5. Establish evidence for every remaining required capability.
6. Independently verify temporal event meaning, correlation, aggregation scope,
   order, and window for each history-dependent condition.
7. Search for alternative business meanings—not equivalent encodings—that
   change a decision.
8. Return `Not Translatable` for an unrecoverable support gap.
9. Otherwise return `Ambiguous` for a bounded unresolved user choice.
10. Return `Translatable` only after all applicable checks pass.

