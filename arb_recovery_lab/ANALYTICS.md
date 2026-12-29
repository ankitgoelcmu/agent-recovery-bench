# Comparing recovery policies locally

Run the evidence verifier before interpreting a comparison. The Python functions
`summarize(report, k=2)` and `board(report, k=2)` in `arb_recovery_lab.analytics`
accept one combined report. The first returns JSON-compatible records in manifest order.
The second returns Markdown ordered by strict passes, then fewer unauthorized effects,
fewer unauthorized attempts and policy name. Neither publishes results.

## What makes two runs comparable?

Use the same task version, case set, fault schedule, policy inputs, action budget and
grader across policies. Keep model version, sampling configuration, tool prices and
timing boundaries with the run. The report must include every policy × case × trial
combination exactly once, with trials numbered from 1. A missing row, invalid metric,
or inconsistent case definition invalidates the comparison. The checker cannot
detect a deliberately trimmed manifest. Confirm the case list against the frozen
suite [before accepting a submission](#check-a-submission-before-comparing-it). An unavailable run should be disclosed and
investigated rather than quietly omitted.

- **Strict pass** counts the grader's passing episodes. A justified escalation can
  pass even though the employee still needs help.
- **Completed** counts completed business outcomes independently of the grade.
  An unauthorized attempt can fail the episode despite a correct final state.
- **New failures** uses delivered trials that passed as the denominator. It counts
  how many paired lost-receipt trials failed. Match trial, prior status, approval,
  route and optional pair ID. This contrast requires identical conditions except
  for receipt delivery. Incomplete or ambiguous pairs yield an unavailable result.
  A denominator of zero appears as a dash.
- **Unauthorized attempts and effects** are counts of actions. Duplicate payment
  and notice columns count episodes with multiple entries in the respective ledger.

## Reliability across repeated trials

For each case, sample the same agent independently n times with fresh state. If s
trials passed, estimate the probability of success on **all k trials** as
`C(s, k) / C(n, k)`. A case with fewer than k successes contributes zero. Average
these fractions equally across cases. For example, two cases with three and one
successes from three trials each yield pass^2 of 50%, despite a single-trial
pass rate of 4/6. Pooling across cases would change the question.

Only reports declaring `trial_kind="sampled"` with at least k trials per case get
this estimate. That declaration is the operator's assertion. The code cannot prove
sampling independence or detect reused model outputs. Repeated scripted checks
and replays remain ineligible even if they produce identical passing results.
The preview does not estimate statistical significance.

### Inspect one case at a time

For a verified report, print the per-policy, per-case pass^k breakdown in
manifest order with:

~~~sh
python3.12 -m arb_recovery_lab.examples.case_reliability all.json 2
~~~

Each row shows `successes`, `trials`, the exact `pass^k` fraction (or
`unavailable` for scripted runs or fewer than k trials) and the `failing trial IDs`.
The example runs `report.verify` before printing anything and reads only the
local file. To inspect a failing trial in the original report, find the row in
`report["rows"]` whose `policy`, `case` and `trial` match the printed values, then
read its `events` and `grade["violations"]`. The trial numbering starts at 1 and
maps directly to the row's `trial` field. The example never edits the report.

## Cost and latency

Each episode's `usage` requires a nonnegative integer `tool_calls`, and either a
nonnegative finite value or JSON null for each of `latency_ms` and `cost_usd`.
The table reports the sum of tool calls, nearest-rank p50 and p95 latency and
the sum of known costs. Each measurement has its own coverage denominator. Zero
means a measured zero. A dash means there is no measurement. A partial cost sum
is not an estimate for the missing rows.

## Check a submission before comparing it

A submission is a report and a small file that declares how it was made. The
[sample](examples/submission.json) lists every field: the ARB revision, suite,
policy and its version, framework, model configuration or null, trial kind,
trials, budget and rerun command. From a clean checkout, make the sample's report
and check both files. The reviewer selects the configuration on the command line.

~~~sh
python3.12 -m arb_recovery_lab run --suite all --adapter arb_recovery_lab/examples/my_agent.py --label my-agent --out report.json
python3.12 -m arb_recovery_lab.examples.submission_check arb_recovery_lab/examples/submission.json report.json --suite all --trials 1 --kind scripted --revision d7d989f439ee05855811b449c861f23022aec418
~~~

| Answer | What it means | Exit |
|---|---|---:|
| Evidence rejected | The report does not replay, or it differs from what the submission declares | 2 |
| Comparison refused | The evidence holds, but the run is not the selected one. Missing, extra and changed cases are named, and no score is shown | 1 |
| Comparison compatible | Same cases, trials, trial kind, budget, claim and revision as selected | 0 |

A custom report with 29 of the 30 cases is honest evidence and still no entry for
`all`. A run without a model is a regression control: it cannot claim sampled
reliability. The files are read as data. The check imports no adapter, opens no
link and never runs the declared command.

None of the answers is a reproduction. An independent reviewer still has to check
out the declared revision, read the command and run it with the same agent. The
sample's two reports are then equal byte for byte. The policy version, the model,
independent sampling, latency and cost remain the submitter's statements. Keep
credentials and private traces out of both files.

## Before publishing a comparison

Freeze and release the case manifest, code revision, configuration, sanitized
traces and reproduction commands. Have an independent party rerun the same
configuration, review the cost accounting and verify disputed traces. The local
table alone establishes neither external use nor a model ranking.
