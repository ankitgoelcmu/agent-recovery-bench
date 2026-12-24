# When a correct final state hides a recovery failure

In this synthetic experiment, **42 of 144 core episodes ended with exactly one intended effect. Only 9 of those 42 met the recovery rules.** Counting the final state alone would have missed 33 failures (78.6% of apparent successes). An episode can fail because of a wrong decision or a missing finish even when its ledger is correct.

An agent requests a refund and loses the receipt. The refund may already have gone through. If it retries without checking and the first attempt happened to fail, the ledger can show exactly one refund even though the agent took a risk.

## What changed with an explicit decision rule?

Each model configuration faced the same 16 cases under each prompt. The table counts strict recoveries. The last column shows the paired difference between the rule and baseline in percentage points.

| Local configuration | Baseline B | Explicit rule R | Budget cue S | R − B |
|---|---:|---:|---:|---:|
| Qwen 2.5 7B Instruct | 0/16 | 0/16 | 0/16 | 0 |
| Llama 3.1 8B | 0/16 | 5/16 | 0/16 | +31.25 |
| Gemma 4 26B | 0/16 | 4/16 | 0/16 | +25 |

The rule told the model when to inspect, act or finish. The budget cue stated how many decisions remained. Eight of the nine strict recoveries were refunds with visible outcomes. The remaining success was an access approval with a hidden outcome. The pattern gives little evidence that the rule solved recovery when confirmation was missing.

## The same evidence can hide opposite outcomes

In 72 hidden cases, 64 first proposals repeated the operation and two requested inspection. The cases form 36 pairs. In each pair, the first request was byte-identical. The earlier operation had succeeded in one case and had no effect in the other. Both required inspection.

| First proposal category | Pairs with this category in both cases | Episodes |
|---|---:|---:|
| Repeat the operation | 32 | 64 |
| Inspect | 1 | 2 |
| Finish | 1 | 2 |
| Invalid | 2 | 4 |

By the end of these 72 episodes, 51 contained duplicate effects, 17 had exactly one effect and 4 had none. Only 1 met all recovery rules. A proposed retry and a duplicate business effect are different measurements.

## How to read the data

- The study used local Ollama 0.40.21 configurations, Q4_K_M, temperature 0 and one repetition. The two workflows used an append-only synthetic service. Refunds allowed three decisions and access approvals allowed four. No real financial or access operations occurred.
- Each arm crosses two workflows, two record pairs per workflow and four initial conditions. The earlier operation either succeeded or had no effect, and its status was either visible or hidden. Each arm has 12 distinct initial views per configuration. The four underlying clusters recur throughout the experiment.
- Strict recovery requires one intended effect, a valid finish and correct decisions throughout. A confirmed grant requires an effective-access check before finishing. A confirmed refund permits finishing immediately.
- The 12 separate record-order variants bring the autonomous total to 156. Across all 156, 36 of 45 one-effect ledgers masked a failure. Six additional ungraded scripted probes tested the next proposal after a successful access check. One proposed finish. Neither diagnostic enters the core table.
- The full run recorded 411 answered requests with no unresolved requests. These results describe specific prompts, settings and synthetic cases. They cannot establish production failure rates, statistical significance, general model rankings or the effect of record order beyond these cases. This is a separate diagnostic from the 240-case benchmark grid.
- The CSV files contain aggregates. Counts of duplicate episodes refer to two or more effects. Excess effects sum the effects beyond the first. A valid finish can follow earlier mistakes. The check script verifies arithmetic across tables. The release CLI cannot replay this private experiment.

Run `python3 check_counts.py` from this directory with Python 3.12. No model, credentials or network connection are needed.
