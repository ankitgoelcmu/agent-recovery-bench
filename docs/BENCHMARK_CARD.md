# Agent Recovery Bench · benchmark card

Use ARB to compare how two builds of an agent handle the same interruption.
For example, if a refund request times out, does the agent check whether the
credit posted before retrying? Inspect the recorded actions and effects to
distinguish a risky retry from a second credit.

## Choose the denominator

| Inventory | What it measures | Where the count comes from |
| --- | --- | --- |
| **240 expanded simulator cases per seed** | Decisions with incomplete evidence, missing replies and restored sessions | [Eight workflows](SCENARIOS.md) each contribute 6 evidence decisions, 8 blackout trials and 16 combined trials. The [generator](../recovery_bench/scenarios.py) produces 48 + 64 + 128 cases. |
| **51 Recovery Lab cases** | Recovery across handoffs, competing workers and changes in authority | The [Lab roster](../arb_recovery_lab/paired_suite.py) combines [30 reimbursements](../arb_recovery_lab/scenarios.py), [15 checkouts](../arb_recovery_lab/checkout.py) and [6 rollbacks](../arb_recovery_lab/rollback.py). |
| **40 matched controls** | What changes when the original reply is available? | The [control mapping](../arb_recovery_lab/paired_suite.py) excludes 8 reimbursements that already have a receipt and 3 still pending. The [paired suite guide](../arb_recovery_lab/PRS.md) explains how to verify the pairs. |

The legacy simulator suite is separate. For Lab coverage, use all 51 recoveries.
For a paired comparison, use only the 40 eligible recoveries and their own
controls. Report the selected cases and eligible count for each metric.
Mark missing measurements as missing. Reserve zero for a measured zero.

## Interpret a run

The project defines synthetic workflow rules, records and simulated effects.
A simulator seed changes fixture details such as record IDs and presentation
order. The same workflows recur across seeds, and cases share histories.
A single seed cannot show how sensitive the result is to those choices.
Repeating the grid does not create independent tasks or establish
production failure rates, crash safety or compliance. See the
[benchmark contract](BENCHMARK_SPEC.md) and [limitations](LIMITATIONS.md).

Record the revision, suite, manifest hash, policy, engine, seed and repeats.
For [model runs](PROMPT_SPEC.md), record the model version, prompt version, tool interface
and sampling settings. Changing these can change the actions an agent takes
even on identical cases. Keep them fixed when isolating a code change.
Link each result to the original experiment report and its configuration.
A scripted run cannot establish a model ranking.

## Maintenance and corrections

ARB is distributed under the [Apache License 2.0](../LICENSE). Cite the
revision you used. [Discuss changes](../CONTRIBUTING.md) to fixtures,
scoring or verdicts with the maintainers before implementation. A favorable
comparison cannot override a mandatory [gate requirement](VERDICT_CONTRACT.md).
To [challenge a result](RESULT_CORRECTIONS.md), link the original report
and provide a minimal synthetic replay showing the first disagreement.
Preserve the original evidence and link any confirmed correction separately.
