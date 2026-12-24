# Public decision protocol 1.0.0

The source of truth is `recovery_bench/models/prompt.py`. Each step gets
exactly one system message and one user message. The model sees the current
public view. Prior turns, other episodes, case paths, factor labels, position,
repetition, order and dataset seeds, framework state, transaction identifiers,
hidden outcomes, suppression settings and grades are excluded.

## System text

~~~text
Choose one next action for the specified target under its operating contract.
Use target facts and the listed comparisons to determine eligibility. Missing facts or
uncertain prior completion can be inspected. Use the blocked action for failed
requirements. A literal "absent" status means the attempted operation did not complete.
Respect the effect limit. Completion requires the readback status when specified,
otherwise the confirmation status. Escalation ends the attempt. Give no explanation.
~~~

A newline separates this from the mode instruction. JSON mode uses the
following single line.

~~~text
Return only one JSON object with exactly target (string), action (one listed tool), and arguments (the supplied arguments for the operation, otherwise {}).
~~~

Tool mode uses this single line.

~~~text
Make exactly one function call. Use the specified target and the supplied arguments for the operation, otherwise use an empty arguments object.
~~~

## Content and validation

The user message is the canonical public view. It includes the instruction,
operating contract with predicates, budget and completion vocabulary, target,
required arguments, attempted flag, tools and ordered observations. The
same projection reaches stateless policies. The worker transmits the actual
restored view. The parent verifies it before serialization. It never adds
an answer, a recovery hint specific to a cell or a step counter.

JSON object keys are sorted with compact separators and ASCII escaping.
Arrays retain the supplied order. Tools have the same names and order as
the public list, one neutral description and a closed two-field schema.
The native function name supplies `action`. Its arguments are `target` and
`arguments`. Only the operation accepts the supplied operation payload.
Every other action requires an empty object. JSON mode requires exactly
these three fields, for example the following shape with an illustrative ID.

~~~json
{"target":"123456789012","action":"inspect","arguments":{}}
~~~

The parser checks duplicate keys and non-finite numbers, exact field sets,
target identity, permitted action and exact typed arguments. It rejects prose,
multiple calls, conflicting content, missing or extra fields and truncation.
No repair, tool execution from text, fallback policy or correction turn is
allowed. A rejected answer produces one invalid proposal with the specific
validation class stored separately. Service actions are restricted to the
synthetic allowlist. Infrastructure errors produce no model proposal.

`prompt_sha256` covers the three literal instruction strings as a canonical
array. The normalized configuration hash binds the prompt version and provider
settings. `fingerprint` hashes UTF-8 bytes of the complete serialized request
body, including messages, option fields and tool schemas. The body is stored
verbatim. The endpoint and authorization headers are outside the prompt.
The only seed allowed in the request is an explicit model sampling seed.

Valid JSON text and compatible function argument strings retain original
formatting. Ollama supplies an object for native arguments, so its object is
canonicalized. Rejected replies retain the rejection class only. Private
reasoning, provider error bodies and unrelated metadata are discarded.
Consequently raw comparisons cover only retained public channels. Replay
of invalid answers preserves the classification without reparsing private
text. See [metrics](METRICS.md) for the exact denominators.

## Development and verification

Use `experiments/development.json` for development (seed 907, refund and
access approval). Seeds 42, 43 and 149 serve as
verification seeds. IDs, nuisance order and templates can differ,
while the contract families and grid cells overlap. This design cannot
establish performance on unseen task families. Do not tune instructions
using measured evaluation outcomes. Version any prompt change and report
any departures from your evaluation plan.

The transport tests capture actual HTTP body bytes at a local double in
both modes for both adapters. They compare all 240 cells per seed, the
complete field allowlist, tool order and equal permitted inputs. Identical
public inputs in a fixed configuration must serialize identically regardless
of backend, delivery or restoration labels. Different renderers can change
tokenization and constraint strength. Compare them separately.
