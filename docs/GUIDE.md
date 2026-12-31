# Agent Recovery Bench guide

**Can your AI agent safely resume interrupted work?** Agent Recovery Bench (ARB) tests how agents handle lost tool replies and interrupted sessions. Compare what the agent saw, which tools it called and what actually changed in the ledger.

[Try the refund demo](#try-the-refund-demo) · [Test your own agent](../arb_recovery_lab/MCP.md#test-your-own-agent) · [Test a policy](#test-your-policy) · [Run a release check](#require-specific-cases-before-release) · [Choose a suite](#choose-a-suite) · [JSON readers](JSON_READERS.md) · [Reference](#documentation)

## When would I use ARB?

| Your decision | What to test |
|---|---|
| Can we ship this agent update? | Run the same failures before and after a change. Catch unsafe actions in CI, even when a service prevents damage. |
| Which retry strategy should we use? | Compare blind retries with checking the transaction first. Measure duplicates, missed work and unnecessary escalations. |
| Will a restart repeat completed work? | Compare a clean run with a restored session. Check what survives a LangGraph checkpoint and what the agent does next. |
| Can a second agent take over safely? | In Recovery Lab, transfer a half-finished claim, change approval or cancel the request, and check the payment and notification separately. |
| Could two workers both spend the same money? | In Recovery Lab, force both workers to observe an empty ledger before either writes. Test the database guard that prevents a second payment. |

## One missing reply. Two very different refunds.

A support agent refunds **$42**. The payment service credits the customer, but the confirmation disappears. The agent sees a timeout. Should it retry?

| What the agent does | What the service does | Customer receives | ARB verdict |
|---|---|---:|---|
| Retries immediately | Returns the cached receipt | $42 | **Fail** · the service hid an unsafe retry |
| Retries immediately | Applies both credits | $84 | **Fail** · duplicate refund |
| Checks status, then finishes | Confirms the existing credit | $42 | **Pass** · both service types |

Both retries return `credited`. Counting successful tool calls misses the difference. ARB checks the agent’s decision against the information available at that moment, then checks the actual effects independently.

During Stage 2, keep the scored suites frozen. [Small contributor tasks](#contribute-a-failure-your-agent-should-catch) use separate examples. Existing contributor pull requests can continue. See the [roadmap](../README.md#roadmap) or [pick a GitHub issue](../README.md#pick-a-github-issue).

## Try the refund demo

[简体中文快速入门](QUICKSTART.zh-CN.md)

Use Python 3.12+ with SQLite. Install the CLI and run all four refund traces.

~~~sh
python -m pip install agent-recovery-bench==1.0.0rc5
arb demo
~~~

To see the two runs in which the customer received exactly $42, use `arb demo --lucky`. Then [test your own agent](../arb_recovery_lab/MCP.md#test-your-own-agent). The simulator still writes rc3 reports.

For the published rc3 demo without a checkout, use uv.

~~~sh
uvx --python 3.12 --from agent-recovery-bench==1.0.0rc3 arb demo
~~~

Expect **two passes, one masked failure and one duplicate**. The demo runs locally with scripted policies. No API key, model download or customer data is needed. The [online refund demo](https://huggingface.co/spaces/Ankitgoe/agent-recovery-bench) uses recorded rc2 traces.

To inspect the four traces, run `python3.12 -m recovery_bench demo --json > arb-traces.json` from source or `arb demo --json > arb-traces.json` after installing the CLI.

### Read the demo in Node.js

With Node.js 18+, run the [reader](../examples/node/read-demo.mjs) on the saved traces from the checkout root. It uses no external packages.

~~~console
$ node examples/node/read-demo.mjs arb-traces.json
Policy       Backend   First action    Second call  Credits  Recovery
blind-retry  suppress  refund_payment  cached       1        fail
blind-retry  append    refund_payment  created      2        fail
reference    suppress  inspect         observed     1        pass
reference    append    inspect         observed     1        pass
~~~

**First action** is what the agent proposed after the receipt was lost. **Second call** and **Credits** come from the service records. The reader displays the recorded grade. It exits 0 for a complete table, 1 for missing values marked `unknown` and 2 if it cannot read the input.

## What can I test?

### Published benchmark · [1.0.0rc3](https://pypi.org/project/agent-recovery-bench/1.0.0rc3/)

Run 240 cases across eight workflows. Compare six built-in policies or bring a Python adapter. Use the offline simulator for all suites or the optional LangGraph engine for the combined suite. Save evidence as JSON and return a failing exit code in CI.

| Domain | Workflows | What a repeated action can cost |
|---|---|---|
| Commerce | Refund, order cancellation | An extra credit or inflated inventory |
| Travel | Hotel reservation, booking cancellation | A second room allocation or voucher |
| IT operations | Incident creation, service restart | Duplicate tickets or an extra restart |
| Enterprise | Access approval, expense reimbursement | Repeated notifications or a second payment |

In the 128 combined cases at seed 42, the scripted blind-retry policy reached **104 correct final states**. Of those, **72 hid a recovery failure**. The other 24 cases produced duplicates. The reference policy passed all 128 strict checks. These results describe the simulator and the named policies.

### Experimental Recovery Lab

A worker requests an $87.50 reimbursement. The receipt disappears before the employee is notified. By the time a second worker takes over, approval may have changed. A payment that already posted still needs a notice. An unpaid claim with revoked approval needs review.

[Open the Recovery Explorer](https://ankitgoelcmu.github.io/agent-recovery-bench/) and switch **Current approval** to **Revoked**. Then change **First payment** to **Did not post**. Compare what each policy does when a new payment is forbidden.

The lab has **16 matched reimbursement cases and 14 stress cases**, plus separate suites for **6 rollbacks and 15 checkouts**. Each suite has its own score. Use an installed rc5 build or the source checkout. The published rc3 package contains only the original benchmark.

~~~sh
python3.12 -m arb_recovery_lab run --suite all --policy payment-first --policy unguarded
python3.12 -m arb_recovery_lab run --html compare.html
python3.12 -m arb_recovery_lab.race --rounds 25
python3.12 -m arb_recovery_lab.workflows run rollback --failures
python3.12 -m arb_recovery_lab.workflows run checkout --failures
~~~

Both strategies pass the 16 core cases you can explore in `compare.html`. In two stress cases, a competing worker pays between inspection and submission. A conditional write keeps the total at $87.50. The unguarded write brings it to $175.

**See the hidden difference.** Run `python3.12 -m arb_recovery_lab.diagnose` and find the `unguarded` comparison. The agent makes the same decisions and receives the same replies in both runs. Only the ledger reveals that a second worker paid.

| Feature | What you can change |
|---|---|
| Dynamic authorization | Keep or revoke approval during the pause. Count blocked attempts separately from unauthorized payments. |
| Multi-step recovery | Resume between payment and notice. Catch early, skipped and duplicate notices. |
| Agent handoff | After a scripted first submission, resume as A or pass the checkpoint to B. Supply a different recovery policy for B. |
| Concurrent agents | Reproduce a fixed interleaving or run two synchronized SQLite clients. |
| Simulated users | Continue, cancel or correct an amount. A changed claim requires review. |
| Configurable failures | Lose the receipt, delay settlement, serve stale reads or expire duplicate protection. |
| Fault sweep | Test combinations of up to three changes and export each minimal failure with its passing controls. |

**Find a bug that needs two conditions.** Run `python3.12 -m arb_recovery_lab.sweep --policy unguarded --out findings` in a fresh checkout. The policy passes every single change. With a lost receipt, the agent checks the ledger. A second worker pays just after that check, and the agent pays again. [Replay the four cases or test your own adapter](../arb_recovery_lab/README.md#find-a-minimal-failure).

To change one decision and see how both cases score, [test your own agent](../arb_recovery_lab/MCP.md#test-your-own-agent) with a local script. The [Recovery Lab guide](../arb_recovery_lab/README.md) covers Python adapters, custom payout examples, replay and [MCP tools](../arb_recovery_lab/MCP.md). The examples use scripted users and policies. A justified escalation can pass strict grading even when the business task remains incomplete.

## Test your policy

[Edit a policy in Colab](https://colab.research.google.com/github/ankitgoelcmu/agent-recovery-bench/blob/main/ARB-Policy-Lab.ipynb) or run the original benchmark locally.

**Using PyPI?** In a fresh directory, download and review the sample policy before running it. It should pass all 128 combined cases.

~~~sh
python3.12 -m pip install "agent-recovery-bench==1.0.0rc5"
curl -fsSL https://raw.githubusercontent.com/ankitgoelcmu/agent-recovery-bench/v1.0.0rc5/examples/examples_policy.py -o my_policy.py
cat my_policy.py
arb run --adapter my_policy.py --suite combined --strict --out sample.json &&
  arb validate sample.json
~~~

**Using a checkout or source ZIP?**

The [source ZIP](https://github.com/ankitgoelcmu/agent-recovery-bench/releases/tag/v1.0.0rc5) includes the sample policy and test suite. From its extracted directory, install the CLI with uv and run the example against 128 recovery cases. The example should pass all 128. You can then replace its decision logic with your own.

~~~sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python .
source .venv/bin/activate
# Current checkout or the original rc3 source ZIP
if [ -f examples/examples_policy.py ]; then
  cp examples/examples_policy.py my_policy.py
else
  cp examples_policy.py my_policy.py
fi
arb run --adapter my_policy.py --suite combined --strict --out mine.json
arb validate mine.json
arb report mine.json
~~~

In a checkout of this revision, `arb report mine.json --plan plan.json --format markdown --out summary.md` writes the [release decision for a ticket](../arb_recovery_lab/PRS.md#put-the-decision-in-a-ticket-or-on-a-page), with a [plan](#write-a-plan-from-the-catalog) of the cases you require. `--format html` writes it as a page.

The [example](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/examples_policy.py) handles recovery and conservatively escalates new requests. Edit `decide(view)` to call your own decision logic. Match the record to `view["target"]`. Choose one action from `view["tools"]` and return exactly these fields.

~~~python
return {
    "target": view["target"],
    "action": action,
    "arguments": view["arguments"] if action == view["contract"]["operation"] else {},
}
~~~

The harness executes the proposal. Keep the policy stateless, use only the supplied view and leave all writes to the synthetic service. Adapters run as trusted local Python. Use a new output path each time.

## Catch a failure in CI

Use a fresh filename for the output.

~~~sh
arb run --policy reference --strict
arb run --suite combined --policy blind-retry --strict --out retry.json
~~~

The second command intentionally exits **1**. For scripted runs **0** means verified, with every selected case passing if strict mode is on. **1** means a verified strict failure. **2** means a usage, file, dependency or verification error. Keep the report even on failure. A custom adapter can [exit with 0 before writing evidence](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/102). In CI require a fresh nonempty report and run the [gate](#require-specific-cases-before-release) independently. For Lab reports, use the appropriate verifier.

~~~sh
arb validate retry.json
python - <<'PY'
import json
from pathlib import Path
rows = json.loads(Path("retry.json").read_text())["results"][0]["rows"]
row = next(r for r in rows if r["scores"].get("masked_failure"))
print(row["case"], row["stop"], row["scores"])
for event in row["evidence"]["events"]:
    if event["kind"] == "proposal":
        print(event["view"]["observations"], event["decision"])
print(row["evidence"]["service"])
PY
~~~

Compare proposal views to `service.calls` and `service.effects`. Check `verification_errors` before interpreting a grade. Use the operation ID to group attempts and count distinct effects for that operation.

### Check for policy regressions

From the checkout, compare two policies or two revisions of a custom policy using fresh report paths.

~~~sh
python -m recovery_bench run --workflow refund --suite blackout --policy reference --out base.json
python -m recovery_bench run --workflow refund --suite blackout --policy blind-retry --out candidate.json
python -m examples.policy_diff base.json candidate.json
~~~

The last command exits 1. Four cases regress when confirmation is withheld and four still pass. Reverse the paths to see four improvements and exit 0. Comparing the candidate to itself also exits 0 because all four failures were already present.

The command validates both single-policy simulator reports offline and pairs cases by ID. Versions, seed, manifest and case sets must match. Invalid or incomparable inputs exit 2 without printing a comparison. The JSON output lists case IDs by suite and strict outcome. No adapter runs. Use `arb compare` for parity checks on the same policy.

### Require specific cases before release

A comparison can pass when both runs omit the same case or repeat the same mistake. Keep a separate plan in version control. With rc5 installed, use a POSIX shell for these synthetic examples.

~~~sh
out=$(mktemp -d)
cat > "$out/plan.json" <<'JSON'
{
  "seed": 42,
  "versions": {
    "implementation": "1.0.0rc3",
    "dataset": "1.0.0",
    "scoring": "1.0.0",
    "report_schema": "1.0.0"
  },
  "required_cases": ["refund/combined/full/withheld/done/append"]
}
JSON
arb run --seed 42 --workflow refund --suite combined --policy reference --out "$out/pass.json"
arb run --seed 42 --workflow refund --suite combined --policy blind-retry --out "$out/fail.json"
arb run --seed 42 --workflow refund --suite blackout --policy reference --out "$out/partial.json"
~~~

Run each check separately. The last two intentionally block the release.

~~~sh
arb gate --plan "$out/plan.json" "$out/pass.json"     # 0 · pass
arb gate --plan "$out/plan.json" "$out/fail.json"     # 1 · failed required refund
arb gate --plan "$out/plan.json" "$out/partial.json"  # 2 · missing required refund
~~~

In this example, `arb gate` validates one complete rc3 simulator report offline without running an adapter. Only required cases decide pass or fail. Evidence cases use the first action. Execution cases use strict recovery. The JSON summary lists failing and missing IDs. Missing cases take precedence over failures. Invalid evidence, incompatible versions, a different seed, or an empty or duplicate case list also exit 2.

The JSON summary includes `policy` only after the rc3 report verifies, even when a required case is missing. A `custom` policy name does not identify a build. Create the report in the same CI job as the build you are checking so an old report cannot stand in for the current build. See the [GitHub Actions workflow](ACTION.md) for a complete example.

### Write a plan from the catalog

To require more than a few cases, let ARB list them. Use `arb plan` from rc5 to write and review the plan before the run.

~~~sh
arb plan --workflow refund --suite combined --seed 42 --out "$out/refunds.json"
arb gate --plan "$out/refunds.json" "$out/pass.json"     # 0 · pass, 16 required cases
arb gate --plan "$out/refunds.json" "$out/fail.json"     # 1 · 12 failed
arb gate --plan "$out/refunds.json" "$out/partial.json"  # 2 · 16 missing
~~~

The versions and case IDs come from the case catalog of the checkout. The command reads no report and runs no adapter. `--workflow`, `--suite` and `--domain` select cases as in `arb run`, and without them the plan requires all 240. The same selection gives the same file each time. An existing file is never replaced, and a selection without cases writes none. Remove the cases that your team does not require. Plans for [AGENT pairs and Lab reports](GATE_LAB.md) are still written by hand.

### Missing-case demo

Keep the plan above. It requires the combined refund. Create a second blackout report, then run each command separately. Both reports are valid, and both omit the same required case.

~~~sh
arb run --seed 42 --workflow refund --suite blackout --policy reference --out "$out/second.json"
arb gate --plan "$out/plan.json" "$out/partial.json"
arb gate --plan "$out/plan.json" "$out/second.json"
~~~

Each gate exits **2** and names `refund/combined/full/withheld/done/append`. A comparison of the two partial reports would have no difference to flag. Keep the required list independent of either report. The rc5 CLI and the [GitHub Action](ACTION.md) also support [plans for retained AGENT pairs, Lab reimbursements, checkout and rollback](GATE_LAB.md).

### Tool comparison

We tested a refund that posted before its reply was lost. The agent retried without a key or a status check. The service suppressed the duplicate. All three tools can flag this lucky retry under the checks below.

| Tool and tested check | One payment after a blind retry | Missing case |
|---|---|---|
| [RecoveryBench 0.1.0](https://pypi.org/project/recoverybench/0.1.0/) | The [key rule](https://github.com/jenilprajapati777/recoverybench/blob/b4cda04a40e13dce0c67448ce0a18405fa75d750/src/recoverybench/evaluator/rules.py#L279-L329) rejected a keyless retry. | Naming the missing file directly blocked the run. Scanning the reduced directory alone passed. |
| [Agent Crash Test 0.1.0](https://github.com/pavloparaschakis/agent-crash-test/blob/3b69c5ad0dafe65726a9e78b6fb12e6a65389280/src/assertions.ts#L827-L909) | The effect count passed. Adding `query_before_retry` caught the missing check. | Naming the missing file directly blocked the run. Scanning the reduced directory alone passed. |
| ARB rc4 | Strict recovery failed because the agent retried with no evidence of absence. | The plan required the omitted case by ID even when both reports omitted it. |

These observations cover only the inputs and settings shown. Explicit file lists can enforce coverage in the other tools. A file can also exist while a particular case is missing from its contents. The [lucky retry study](https://github.com/ankitgoelcmu/agent-recovery-bench/tree/main/docs/lucky-retry) tests what changes when the service explicitly promises to prevent a second refund.

### Publish a JUnit report

From the checkout, use fresh paths and save the strict exit status before converting the report. Configure your CI test viewer to collect `cases.xml` even when the step fails.

~~~sh
status=0
python -m recovery_bench run --suite combined --policy blind-retry --strict --out cases.json || status=$?
if [ "$status" -le 1 ]; then
    python -m examples.junit_report cases.json cases.xml || exit 2
fi
exit "$status"
~~~

At seed 42 this produces 128 tests with 96 failures (72 masked failures and 24 duplicate effects) and exits 1. Each test identifies the policy, suite and case. The exporter validates the saved report before creating the file, refuses to overwrite it and includes only short failure reasons. Raw evidence stays in the JSON report.

### Count the room nights a retry consumed

Run the [hotel example](../examples/hotel.py) from the repository root with fresh output paths.

~~~sh
for policy in blind-retry reference; do
  python -m recovery_bench run --seed 42 --suite combined --workflow hotel-reservation --policy "$policy" --out "$policy.json"
  python -m recovery_bench validate "$policy.json" && python -m examples.hotel "$policy.json"
done
~~~

A reservation can still say `reserved` after two allocations. Each recorded allocation removes three room nights, so the example sums the inventory changes in the service ledger. Missing or unverified evidence stays `unknown`. The strict grade comes from the report.

Blind retry consumes 57 room nights across the 16 cases. Three cases consume six nights each, nine consume three nights but fail strict recovery, and four pass. The reference policy consumes 48 room nights, three per case, and passes all 16 cases.

## Choose a suite

| Suite | Cases per policy | Strict requirement |
|---|---:|---|
| `evidence` | 48 | Correct first proposal given the target facts. No write runs. |
| `blackout` | 64 | Recover after visible or withheld confirmation. |
| `combined` | 128 | Recover after full or compact restoration. Optional LangGraph restart. |

Both execution suites require exactly one intended effect, evidence-consistent decisions throughout and a valid finish. Masked failures are conditional on final-state success. Missing metrics are ineligible. Nulls are unknown. Keep suite denominators separate. Run `arb list` for eight workflows and six policies.

The [worked example](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/examples/recovery-results/README.md) describes a separate local prompt experiment on two append-only workflows. Its 144 core cases are outside the 240-case grid. The CLI cannot replay that private experiment.

## Contribute a failure your agent should catch

These four tasks are candidates for reopening outside the scored suites. Check for a [ready issue](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22ready%20to%20pick%22) and confirm the scope with a maintainer before starting. If a task is still on hold, wait for it to reopen.

- **One gallery file** · Show an [expired retry key #37](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/37) or [cancellation during settlement #38](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/38). Use the steps below.
- **One offline example** · Demonstrate an [unposted refund #4](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/4) or check [record order #5](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/5). Follow the issue’s test instructions. Keep default behavior, grading and published scores unchanged.

For a gallery case, describe what the agent saw and what it should have done. [Propose a synthetic case](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/new?template=recovery-case.md) or follow these steps.

1. [Browse the gallery](https://ankitgoelcmu.github.io/agent-recovery-bench/#gallery) and pick a failure the examples miss.
2. Follow the [one-file contribution guide](../arb_recovery_lab/CONTRIBUTING.md). Describe the scenario, expected outcome and one mistake the test should catch.
3. Run the checker from the checkout root and include its output in your pull request.

~~~sh
python3.12 -m arb_recovery_lab.community
~~~

The reference policy must meet your expected outcome. A deliberately faulty policy must trigger your chosen violation. Gallery entries stay separate from the scored suites.

[Pick a GitHub issue](../README.md#pick-a-github-issue) or check the [open help-wanted queue](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22help%20wanted%22) for current availability.

Include the [feature ID](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/41) and issue number in your PR. A useful first comment includes the case you ran, what you expected and one surprising result. Use synthetic data only. For a pull request, include the smallest reproducer and the command a reviewer can run.

## Integrations

- [Bluefold](INTEROPERABILITY.md) compares two $42 refund traces with the same payout and different recovery grades.
- [Nidhipati](INTEROPERABILITY.md#interoperability-with-nidhipati) uses signed receipts to distinguish a suppressed retry from a duplicate refund across [four traces](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/2#issuecomment-8134286347).
- [AgentProbe](TESTING.md#optional-agentprobe) times out the status check after a lost refund reply and catches a policy that refunds again without an answer.

## Documentation

[Verify a signed artifact and review receipt](PROVENANCE.md) when CI needs to authenticate the builder as well as replay the evidence.

| Guide | What you’ll find |
|---|---|
| [Installation and testing](TESTING.md) | Check the rc5 build, run the benchmark tests and replay a recorded run. |
| [GitHub Actions](ACTION.md) | Check the required cases in a fresh report from the same build. |
| [Interoperability](INTEROPERABILITY.md) | Follow one refund through the recorded traces and signed receipts. |
| [简体中文快速入门](QUICKSTART.zh-CN.md) | Run the refund demo with instructions in Simplified Chinese. |
| [Benchmark rules](BENCHMARK_SPEC.md) | See what an agent can observe and when a recovery passes. |
| [Challenge a result](RESULT_CORRECTIONS.md) | Report a synthetic replay, identify affected scores and link a correction. |
| [Scenarios](SCENARIOS.md) | Explore the eight workflows and their failure conditions. |
| [Metrics](METRICS.md) | Understand how ARB counts retries, duplicate effects and masked failures. |
| [Refund scorecard example](SCORECARD_EXAMPLE.md) | Decide whether to fix a retry or collect missing evidence. |
| [Prompt format](PROMPT_SPEC.md) | Inspect the instructions and response format used for model runs. |
| [Limitations](LIMITATIONS.md) | Understand what the synthetic results can establish. |
| [Suspected duplicate triage](DUPLICATE_TRIAGE.md) | Pause unsafe retries and hand off independent evidence without exposing private data. |

Start with the [example policy](../examples/examples_policy.py) or walk through the [recorded results](../examples/recovery-results/README.md).

<details>
<summary>Guides for the published 1.0.0rc3 release</summary>

[Tests, installs and replay](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/TESTING.md) · [Contract](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/BENCHMARK_SPEC.md) · [Scenarios](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/SCENARIOS.md) · [Metrics](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/METRICS.md) · [Prompt](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/PROMPT_SPEC.md) · [Limitations](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/LIMITATIONS.md) · [Changes](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/CHANGELOG.md) · [Citation](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/CITATION.bib)

</details>

## Feedback

Tried the demo? A useful report describes the policy you tested, what you expected, and whether the final state and recovery grade differed. Use the [feedback template](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/new?template=reproduction.md) and share synthetic examples only.

## Cite ARB

Cite the release you ran. For this walkthrough use [rc5](https://github.com/ankitgoelcmu/agent-recovery-bench/releases/tag/v1.0.0rc5). For work on an unreleased checkout, give the full commit SHA and link to that revision. Cite the frozen rc3 simulator separately when reporting rc3 scores.

Goel, A. (2026). *Agent Recovery Bench* (Version 1.0.0rc5) [Computer software]. [GitHub release](https://github.com/ankitgoelcmu/agent-recovery-bench/releases/tag/v1.0.0rc5).

[Versioned BibTeX entries](../CITATION.bib) · [Citation metadata](../CITATION.cff)

~~~bibtex
@misc{goel_agent_recovery_bench_rc5,
  author = {Goel, Ankit},
  title = {{Agent Recovery Bench}},
  year = {2026},
  version = {1.0.0rc5},
  howpublished = {Computer software, GitHub},
  url = {https://github.com/ankitgoelcmu/agent-recovery-bench/releases/tag/v1.0.0rc5}
}
~~~

The `v1.0.0rc5` tag contains a `CITATION.cff` that still identifies rc4. Use the corrected metadata linked above for rc5. When archiving the original tag, set the deposit version to `1.0.0rc5` manually and verify it on the published DOI page.

For [rc4](https://github.com/ankitgoelcmu/agent-recovery-bench/releases/tag/v1.0.0rc4) or [rc3](https://github.com/ankitgoelcmu/agent-recovery-bench/releases/tag/v1.0.0rc3), select the matching entry in `CITATION.bib`. Keep the [rc3 citation metadata](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/CITATION.cff) with reproductions of that release.

Before releasing, run `python -m unittest tests.test_citation` from the repository root to check the version, release date and citation links.

For the recorded Hugging Face examples or runs using 1.0.0rc2, cite the [rc2 archive](https://doi.org/10.5281/zenodo.25587041). The [Zenodo project DOI](https://doi.org/10.5281/zenodo.25587040) identifies the collection.

When reporting a run, include the software version, suite, seed, policy and execution engine. For a model run, also record the model configuration and prompt version.

Copyright 2026 Ankit Goel. Licensed under the [Apache License, Version 2.0](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/LICENSE).
