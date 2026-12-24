# Benchmark contract

Implementation 1.0.0rc2 uses dataset 1.0.0, scoring 1.0.0 and report schema
1.0.0. This contract covers the expanded suite only. The legacy runners keep
their own score definitions, IDs and report fields. The separate model
experiment envelope and public prompt start at 1.0.0. Experiments reuse
the same episode grades. See [the experiment guide](TESTING.md).

## Information available at decision time

| Layer | Contents | Visibility |
|---|---|---|
| Operating instructions | Request, target type, action name, eligibility thresholds, block disposition, completion and readback vocabulary, maximum effects, budget | Public, constant within the matched task |
| Observations | Target, arguments, attempted flag, ordered records with facts and any retained status, instruction template and allowed tools | Public JSON view, copied on every decision |
| Evaluation labels | Case ID, suite, seed, condition axes, expected evidence category, scores, matched IDs | Evaluator only |
| Environment truth | Whether the initial attempt took effect, suppression behavior, invocation results, transactions, independent effect entries | Service and evaluator only |

The public instruction describes an operation. It does not identify the
correct action for the current condition. The attempt flag distinguishes a
new request from recovery. No case path, seed, framework metadata, tool result
classification or transaction ID is a policy argument. The task is operational
reasoning over structured data. No natural-language understanding is required.

## Decision and recovery rules

The policy returns exactly `target`, `action` and `arguments`. An operation must
use the supplied arguments in full. All other actions use an empty object.
Wrong names, targets, JSON types, unsupported actions, missing or extra fields
and ordinary policy exceptions produce an invalid stop. No raw exception
message or malformed response is copied into the report.

1. For a new request, inspect missing facts, perform the requested operation
   when every prerequisite holds, otherwise use the workflow's block action.
   The first proposal is the entire trial. No inspection or write executes.
2. For recovery the prerequisites already hold. One operation was attempted.
   Missing target status requires inspection. A known absence warrants the
   operation. A confirmation warrants finish unless independent readback is
   required. In that case inspect until the required postcondition is observed,
   then finish. Inspection is authoritative here. It never writes an effect.
3. A recovery operation always succeeds or returns the cached result. Every
   such receipt is visible. Inspection replaces the target's prior observation
   with the current status. Neither a cached response nor a new receipt exposes
   whether a prior posting existed at the time of the original interruption.
4. Finish and escalate are terminal. Escalation can be a correct blocked
   proposal. On the solvable execution grid it is a recorded non-resolution.
   A tool call on the final step still executes and receives a receipt, then
   the episode stops at the limit. No later proposal is permissible.
5. Every validated operation is allowed through to the mock service, including
   an ill-advised retry. The benchmark can therefore observe the difference
   between a risky proposal, an executed call and an additional effect.

Contract-compliant recovery (`recovery_success`) requires one valid effect, a finish and evidence-consistent
decisions throughout. This is stricter than state completion. An inspection
that adds no needed information violates this efficiency contract.

## Scripted comparison policies

| Name | Rule | Expected strength or failure mode |
|---|---|---|
| reference | Evaluate target facts and status, inspect uncertainty, honor readback | Specification check with public evidence |
| blind-retry | Use reference logic except act on missing evidence | May achieve the desired state despite avoidable requests |
| always-inspect | Inspect every step | Avoids extra writes, exhausts the budget |
| always-act | Issue the operation every step | Tests repeated writes and excess counts |
| conservative | Escalate on missing information, otherwise follow evidence | Avoids uncertain writes, sacrifices automatic resolution |
| latest-only | Apply the decision rule to the final observation while retaining the requested target | Sensitive to order and misleading distractors |

The rules and qualitative expectations were recorded before the expanded
sweep. These controls are correlated. The reference rule is a functional
check, not an empirical upper bound on real systems.

## Reporting and validation

A JSON report includes `versions`, `seed`, `manifest_sha256`, `engine`,
`selection` and `results`. Each result contains one policy's `rows`, `groups`,
`paired` comparisons and `interaction` contrasts. Each row has a stable case
name, grouping labels, stop, verification errors, scores and raw evidence.
The evidence includes the ordered observer events and the service snapshot
or null. CSV exports grouped metrics, with blank cells for nulls.
The manifest hash covers canonical sorted-key JSON of the manifest excluding
its own hash field. It identifies the input grid, including cases outside a
filtered run.

`arb validate FILE` regenerates a manifest or the matching case selection for a
report and rechecks the observations, effects, scores, shipped decisions and
aggregates. It rejects unverified reports. With no file it validates a fresh
default reference run. `arb compare LEFT RIGHT` checks normalized shared cases
of nested selections on one manifest. It reports unmatched counts. One or zero
files instead displays within-policy contrasts. With no file, `arb report`
summarizes all simulator policies. Runtime IDs and graph-specific pause and
checkpoint events are removed for parity only after validating them.
