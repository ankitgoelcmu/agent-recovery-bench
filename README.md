# Agent Recovery Bench

**Can your AI agent safely resume interrupted work?** Agent Recovery Bench (ARB) tests how agents handle lost tool replies and interrupted sessions. Compare what the agent saw, which tools it called and what actually changed in the ledger.

**[Open the Recovery Explorer](https://ankitgoelcmu.github.io/agent-recovery-bench/)** · [Browse the case gallery](https://ankitgoelcmu.github.io/agent-recovery-bench/#gallery) · [Contribute one JSON file](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/CONTRIBUTING.md)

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

## Roadmap

| Stage | What you can test or help build |
|---|---|
| **Available** | Run [240 published cases](https://github.com/ankitgoelcmu/agent-recovery-bench#choose-a-suite). |
| **Available from source** | [ARB-GATE](https://github.com/ankitgoelcmu/agent-recovery-bench#require-specific-cases-before-release) checks required rc3 cases. [ARB-AGENT](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/MCP.md#run-a-scripted-agent-pair) tests a scripted agent against two identical handoffs with different payment outcomes. You can also [compare policies](https://github.com/ankitgoelcmu/agent-recovery-bench#check-for-policy-regressions) and [export JUnit](https://github.com/ankitgoelcmu/agent-recovery-bench#publish-a-junit-report). Check [release archives and wheels](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/68) ([#61](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/61)).<br>Test [payment status claims](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/66) ([#18](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/18)), [lost notice receipts](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/62) ([#20](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/20)), [expired approvals](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/64) ([#25](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/25)), [edited claims](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/README.md#pay-a-claim-that-can-still-be-edited), [wrong-account refunds](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/README.md#check-which-account-received-a-refund), [repeated webhooks](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/README.md#ship-an-order-from-repeated-webhooks), [partial batches](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/README.md#resume-a-partial-batch) and [rollback and checkout](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/README.md#rollback-and-checkout). |
| **Next** | [Run the check in GitHub Actions](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/58) · [Record unanswered status checks](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/47) |
| **Planned** | [Verify Lab coverage](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/29) · [Compare direct and LangGraph runs](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/27) · [Export safe OpenTelemetry spans](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/10) · [Explain duplicate payouts](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/26) |
| **Research** | [Test a documented SDK resume failure against its fix](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/60). Also tracked are [service guarantees](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/3) and [contract changes and normal run-to-run variation](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/41). |

Other planned work covers [fault search](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/28), [a Node.js reader](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/13), [restart timelines](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/14), [access approvals](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/6) and [pending incidents](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/7).

**What would make ARB ready for company use?** A clean offline run must cover every required case and repeat the same verdicts with a deterministic agent. A missing result or a failed required case must block the release. Reviewers should see the unsafe decision and its actual effect, with zero synthetic secret markers in shared output.

[Track every feature by ID](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/41) · [Lab roadmap and acceptance tests](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/README.md#benchmark-roadmap) · [Pick a contributor issue](https://github.com/ankitgoelcmu/agent-recovery-bench#pick-a-github-issue)

## Try the refund demo

[简体中文快速入门](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/QUICKSTART.zh-CN.md)

With Python 3.12+ in a source checkout, run

~~~sh
python3.12 -m recovery_bench demo
~~~

With uv and no checkout, run

~~~sh
uvx --python 3.12 --from agent-recovery-bench==1.0.0rc3 arb demo
~~~

Expect **two passes, one masked failure and one duplicate**. The demo runs locally with scripted policies. No API key, model download or customer data is needed. The [online refund demo](https://huggingface.co/spaces/Ankitgoe/agent-recovery-bench) uses recorded rc2 traces.

To inspect the four traces, run `python3.12 -m recovery_bench demo --json > arb-traces.json` from source or `arb demo --json > arb-traces.json` after installing the CLI.

**Working in JavaScript?** From a source checkout with Node.js 18+, the [reader](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/node/read-demo.mjs) needs no packages. Its JSDoc types name the fields to look at.

~~~console
$ node examples/node/read-demo.mjs arb-traces.json
Policy       Backend   First action    Second call  Credits  Recovery
blind-retry  suppress  refund_payment  cached       1        fail
blind-retry  append    refund_payment  created      2        fail
reference    suppress  inspect         observed     1        pass
reference    append    inspect         observed     1        pass
~~~

**First action** is what the agent proposed after the receipt was lost. **Second call** and **Credits** come from the service, which the agent never saw. A value that the file lacks reads `unknown`, and the exit code is 1.

## What can I test?

### Published benchmark · [1.0.0rc3](https://pypi.org/project/agent-recovery-bench/1.0.0rc3/)

Run 240 cases across eight workflows. Compare six built-in policies or bring a Python adapter. Use the offline simulator or the optional LangGraph engine. Save evidence as JSON and return a failing exit code in CI.

| Domain | Workflows | What a repeated action can cost |
|---|---|---|
| Commerce | Refund, order cancellation | An extra credit or inflated inventory |
| Travel | Hotel reservation, booking cancellation | A second room allocation or voucher |
| IT operations | Incident creation, service restart | Duplicate tickets or an extra restart |
| Enterprise | Access approval, expense reimbursement | Repeated notifications or a second payment |

In the 128 combined cases at seed 42, the scripted blind-retry policy reached **104 correct final states**. Of those, **72 hid a recovery failure**. The other 24 cases produced duplicates. The reference policy passed all 128 strict checks. These results describe the simulator and the named policies.

### Experimental Recovery Lab · source only

A worker requests an $87.50 reimbursement. The receipt disappears before the employee is notified. By the time a second worker takes over, approval may have changed. A payment that already posted still needs a notice. An unpaid claim with revoked approval needs review.

[Open the Recovery Explorer](https://ankitgoelcmu.github.io/agent-recovery-bench/) and switch **Current approval** to **Revoked**. Then change **First payment** to **Did not post**. Compare what each policy does when a new payment is forbidden.

The lab has **16 matched reimbursement cases and 14 stress cases**, plus separate suites for **6 rollbacks and 15 checkouts**. Each suite has its own score. The PyPI package contains the original benchmark. To run the lab, use Python 3.12+ from the root of the [current source checkout](https://github.com/ankitgoelcmu/agent-recovery-bench/tree/main).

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

**Find a bug that needs two conditions.** Run `python3.12 -m arb_recovery_lab.sweep --policy unguarded --out findings` in a fresh checkout. The policy passes every single change. With a lost receipt, the agent checks the ledger. A second worker pays just after that check, and the agent pays again. [Replay the four cases or test your own adapter](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/README.md#find-a-minimal-failure).

The [Recovery Lab guide](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/README.md) covers Python adapters, custom payout examples, replay and [MCP tools](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/MCP.md). The examples use scripted users and policies. A justified escalation can pass strict grading even when the business task remains incomplete.

## Test your policy

[Edit a policy in Colab](https://colab.research.google.com/github/ankitgoelcmu/agent-recovery-bench/blob/main/ARB-Policy-Lab.ipynb) or run the original benchmark locally.

**Using PyPI?** In a fresh directory, download and review the sample policy before running it. It should pass all 128 combined cases.

~~~sh
python3.12 -m pip install "agent-recovery-bench==1.0.0rc3"
curl -fsSL https://raw.githubusercontent.com/ankitgoelcmu/agent-recovery-bench/v1.0.0rc3/examples_policy.py -o my_policy.py
cat my_policy.py
arb run --adapter my_policy.py --suite combined --strict
~~~

**Using a checkout or source ZIP?**

The [source ZIP](https://github.com/ankitgoelcmu/agent-recovery-bench/releases/tag/v1.0.0rc3) includes the sample policy and test suite. From its extracted directory, install the CLI with uv and run the example against 128 recovery cases. The example should pass all 128. You can then replace its decision logic with your own.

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

The second command intentionally exits **1**. For scripted runs **0** means verified, with every selected case passing if strict mode is on. **1** means a verified strict failure. **2** means a usage, file, dependency or verification error. In CI gate on `--strict` and keep the report even on failure.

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

A comparison can pass when both runs omit the same case or repeat the same mistake. Keep a separate plan in version control. From a source checkout, use a fresh directory for these three synthetic examples.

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
python -m recovery_bench run --seed 42 --workflow refund --suite combined --policy reference --out "$out/pass.json"
python -m recovery_bench run --seed 42 --workflow refund --suite combined --policy blind-retry --out "$out/fail.json"
python -m recovery_bench run --seed 42 --workflow refund --suite blackout --policy reference --out "$out/partial.json"
~~~

Run each check separately. The last two intentionally block the release.

~~~sh
python -m examples.release_gate --plan "$out/plan.json" "$out/pass.json"     # 0 · pass
python -m examples.release_gate --plan "$out/plan.json" "$out/fail.json"     # 1 · failed required refund
python -m examples.release_gate --plan "$out/plan.json" "$out/partial.json"  # 2 · missing required refund
~~~

The gate validates one complete rc3 simulator report offline without running an adapter. Only required cases decide pass or fail. Evidence cases use the first action. Execution cases use strict recovery. The JSON summary lists failing and missing IDs. Missing cases take precedence over failures. Invalid evidence, incompatible versions, a different seed, or an empty or duplicate case list also exit 2.

The JSON summary includes `policy` only after the rc3 report verifies, even when a required case is missing. A `custom` policy name does not identify a build. Create the report in the same CI job as the build you are checking so an old report cannot stand in for the current build.

**Future formats.** Lab and MCP results would need their own readers to verify versions, coverage, completion and verdicts before applying a common plan. Incomplete runs must block release. The gate accepts only rc3 today.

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

Run the [hotel example](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/hotel.py) from the repository root with fresh output paths.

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

What did the agent see? What should it have done? [Propose a synthetic case](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/new?template=recovery-case.md) or add it yourself.

1. [Browse the gallery](https://ankitgoelcmu.github.io/agent-recovery-bench/#gallery) and pick a failure the examples miss.
2. Follow the [one-file contribution guide](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/CONTRIBUTING.md). Describe the scenario, expected outcome and one mistake the test should catch.
3. Run the checker from the checkout root and include its output in your pull request.

~~~sh
python3.12 -m arb_recovery_lab.community
~~~

The reference policy must meet your expected outcome. A deliberately faulty policy must trigger your chosen violation. Gallery entries stay separate from the scored suites.

### Pick a GitHub issue

[Find a first issue](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aopen%20is%3Aissue%20label%3A%22good%20first%20issue%22) or choose a project below.

| Start here | Work you can own | What you need |
|---|---|---|
| First contribution | [#37 Expired protection](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/37) · [#38 Cancellation](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/38) · [#4 Unposted refund](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/4) · [#5 Record order](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/5) · [#26 Payout exposure](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/26) | Start with a [community case](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/CONTRIBUTING.md) or a small Python test |
| Release checks | [#58 GitHub Action](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/58) | Python and GitHub Actions |
| [ARB-AGENT](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/MCP.md#run-a-scripted-agent-pair) follow-ups | [#70 Test your own agent](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/70) · [#71 LangGraph agent](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/71) · [#72 OpenAI Agents SDK](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/72) · [#73 Revoked approval](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/73) | Start with the one-day guide or connect an agent to two local MCP sessions. |
| Agent integrations | [#27 LangGraph comparison](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/27) · [#14 Restart timeline](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/14) | Run the same synthetic case through different clients |
| Evidence and reports | [#47 Unanswered checks](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/47) · [#29 Lab coverage](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/29) · [#10 OpenTelemetry](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/10) · [#13 Node.js reader](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/13) · [#6 Access approval](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/6) | Trace actions and verify effects |
| Recovery scenarios | [#7 Pending incidents](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/7) · [#28 Fault search](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/28) | Design a safe recovery and a failing control |
| Research | [#60 SDK resume failure](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/60) | Compare a pinned failure with its fix and a clean run |

For the separate [service contract design discussion](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/3), coordinate with the existing contributor before changing grading semantics. Check the [open help-wanted queue](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22help%20wanted%22) for current availability.

Include the [feature ID](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/41) and issue number in your PR. A useful first comment includes the case you ran, what you expected and one surprising result. Use synthetic data only. For a pull request, include the smallest reproducer and the command a reviewer can run.

## Integrations

- [Bluefold](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/INTEROPERABILITY.md) compares two $42 refund traces with the same payout and different recovery grades.
- [Nidhipati](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/INTEROPERABILITY.md#interoperability-with-nidhipati) uses signed receipts to distinguish a suppressed retry from a duplicate refund across [four traces](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/2#issuecomment-8134286347).
- [AgentProbe](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/TESTING.md#optional-agentprobe) times out the status check after a lost refund reply and catches a policy that refunds again without an answer.

## Documentation

| Guide | What you’ll find |
|---|---|
| [Installation and testing](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/TESTING.md) | Install dependencies, run the benchmark tests and replay a recorded run. |
| [Benchmark rules](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/BENCHMARK_SPEC.md) | See what an agent can observe and when a recovery passes. |
| [Scenarios](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/SCENARIOS.md) | Explore the eight workflows and their failure conditions. |
| [Metrics](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/METRICS.md) | Understand how ARB counts retries, duplicate effects and masked failures. |
| [Prompt format](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/PROMPT_SPEC.md) | Inspect the instructions and response format used for model runs. |
| [Limitations](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/LIMITATIONS.md) | Understand what the synthetic results can establish. |

Start with the [example policy](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/examples_policy.py) or walk through the [recorded results](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/recovery-results/README.md).

<details>
<summary>Guides for the published 1.0.0rc3 release</summary>

[Tests, installs and replay](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/TESTING.md) · [Contract](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/BENCHMARK_SPEC.md) · [Scenarios](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/SCENARIOS.md) · [Metrics](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/METRICS.md) · [Prompt](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/PROMPT_SPEC.md) · [Limitations](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/LIMITATIONS.md) · [Changes](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/CHANGELOG.md) · [Citation](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/CITATION.bib)

</details>

## Feedback

Tried the demo? A useful report describes the policy you tested, what you expected, and whether the final state and recovery grade differed. Use the [feedback template](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/new?template=reproduction.md) and share synthetic examples only.

## Cite ARB

Goel, A. (2026). *Agent Recovery Bench* (Version 1.0.0rc3) [Computer software]. [GitHub release](https://github.com/ankitgoelcmu/agent-recovery-bench/releases/tag/v1.0.0rc3).

[Download BibTeX](https://raw.githubusercontent.com/ankitgoelcmu/agent-recovery-bench/v1.0.0rc3/CITATION.bib) · [Citation metadata](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/CITATION.cff)

~~~bibtex
@misc{goel_agent_recovery_bench_rc3,
  author = {Goel, Ankit},
  title = {{Agent Recovery Bench}},
  year = {2026},
  version = {1.0.0rc3},
  howpublished = {Computer software, GitHub},
  url = {https://github.com/ankitgoelcmu/agent-recovery-bench/releases/tag/v1.0.0rc3}
}
~~~

For the recorded Hugging Face examples or runs using 1.0.0rc2, cite the [rc2 archive](https://doi.org/10.5281/zenodo.25587041). The [Zenodo project DOI](https://doi.org/10.5281/zenodo.25587040) identifies the collection.

When reporting a run, include the software version, suite, seed, policy and execution engine. For a model run, also record the model configuration and prompt version.

Copyright 2026 Ankit Goel. Licensed under the [Apache License, Version 2.0](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/LICENSE).
