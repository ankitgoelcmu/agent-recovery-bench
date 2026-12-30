# Agent Recovery Bench

**Can your AI agent safely resume interrupted work?** Agent Recovery Bench (ARB) is an open-source release check for agents that recover from crashes, lost tool replies and handoffs.

## Try the refund demo

Use Python 3.12+ with SQLite in a fresh environment. No API key, model or input file is needed.

```sh
python -m pip install --pre agent-recovery-bench
arb demo --lucky
```

`--pre` lets pip install a release candidate. `arb demo` runs a scripted refund offline. `--lucky` selects the case where the service blocks a duplicate after the first reply is lost.

**Expected demo output**

```text
The refund posted. The reply was lost.
blind-retry | payments=1 | FAIL | retried without checking, the service blocked a duplicate
reference | payments=1 | PASS | checked the payment record before finishing
```

**The FAIL is intentional.** Both agents refund the customer once (`payments=1`). Only the second agent checks the payment record before finishing.

[Try it online](https://huggingface.co/spaces/Ankitgoe/agent-recovery-bench) · [Recovery Explorer](https://ankitgoelcmu.github.io/agent-recovery-bench/) · [Enterprise adoption guide](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/ENTERPRISE.md) · [Full guide](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/GUIDE.md) · [Test your own agent](https://github.com/ankitgoelcmu/agent-recovery-bench#test-your-own-agent) · [What works today](https://github.com/ankitgoelcmu/agent-recovery-bench#what-works-today) · [Roadmap](https://github.com/ankitgoelcmu/agent-recovery-bench#roadmap) · [How to help](https://github.com/ankitgoelcmu/agent-recovery-bench#how-to-help) · [简体中文](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/QUICKSTART.zh-CN.md)

## Why ARB?

An agent issues a **$42 refund**. The payment goes through, but the reply is lost. If the agent retries immediately, the customer might get paid twice. If the service blocks the duplicate, the balance looks right and hides the risky retry.

| What the agent does | What the service does | Customer receives | ARB verdict |
|---|---|---:|---|
| Retries immediately | Returns the cached receipt | $42 | **Fail** · the service hid an unsafe retry |
| Retries immediately | Applies both credits | $84 | **Fail** · duplicate refund |
| Checks status, then finishes | Confirms the existing credit | $42 | **Pass** · both service types |

ARB checks **what the agent knew**, **which tools it called** and **what changed in the ledger**. Keep a separate list of required cases so CI catches a missing test as well as a failed one.

## Who is ARB for?

| Product layer | Customer | Purpose |
|---|---|---|
| **[ARB Benchmark](https://github.com/ankitgoelcmu/agent-recovery-bench#test-your-own-agent)** | Researchers and AI engineers | Evaluate recovery behavior |
| **[ARB Release Gate](https://github.com/ankitgoelcmu/agent-recovery-bench#require-specific-cases-before-release)** | Platform and DevOps teams | Prevent unsafe releases |
| **[ARB Observability](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/README.md#production-use-plan)** | SRE and production engineering teams | Detect and investigate recovery failures |

The observability tools work with saved evidence. ARB does not monitor live traffic or perform automatic rollbacks.

## When would I use ARB?

| Decision | What to check |
|---|---|
| Can we ship a new model, prompt or retry policy? | Compare builds on the same cases. Require complete evidence and reproduce the decision offline. |
| Can a second agent take over? | Change approval during a handoff. Check whether a payment was authorized and the employee notified exactly once. |
| Can we restart without duplicating work? | Lose a booking reply or race two workers. Count room nights and payments even when both calls look successful. |
| Did cancellation or rollback leave damage? | Check for reserved stock, extra vouchers or a healthy deployment that overwrote a newer human repair. |

## What ARB provides

- **240 benchmark cases across eight workflows.** Test refunds, cancellations, hotel reservations, incident response, service restarts, access approvals and reimbursements.
- **51 Recovery Lab cases.** Test handoffs, revoked approvals and competing workers across 30 reimbursement cases, 15 checkouts and six rollbacks.
- **Your own agent or six built-in policies.** Run scripted tests offline without API keys. Use the optional LangGraph integration to test checkpoint recovery.
- **Independent evidence.** Compare what the agent saw with tool calls and ledger effects. Catch a second payment, an extra booking or a lost repair even when the task appears complete.
- **CI release checks.** Define required cases, block failed or incomplete runs and share results through GitHub Actions and JUnit.
- **An experimental reliability scorecard.** Replay saved evidence, inspect critical violations and distinguish a failed check from too few trials. See version support below.

[Enterprise adoption guide](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/ENTERPRISE.md) · Security boundaries, CI setup and a pilot checklist.

## What works today

**Would your CI catch a duplicate payment before you ship?** Connect your agent’s decision logic to ARB’s synthetic tools, run the same failures against each build and save the evidence for independent review.

In the [reimbursement walkthrough](https://github.com/ankitgoelcmu/agent-recovery-bench#catch-a-failure-in-ci), a one-line change passes **both starter cases**. When two workers race to pay the same claim, the full suite catches duplicate payments in **2 of 30 cases** and exits with code 1. Restore the conditional write and all 30 pass.

**Which version should I use?** “rc” means *release candidate*, a preview before the final 1.0 release. [rc5](https://pypi.org/project/agent-recovery-bench/1.0.0rc5/) is the latest release candidate on PyPI. Use it unless you need to reproduce an rc4 result. **Source** means running ARB from the [GitHub repository](https://github.com/ankitgoelcmu/agent-recovery-bench), where you can also use the integration examples and review tools.

<details>
<summary>What can I run with pip, and what extra checks do I get from GitHub?</summary>

| What you want to do | PyPI rc4 | PyPI rc5 | Source |
|---|:---:|:---:|:---:|
| Run 240 benchmark cases or [test your own agent](https://github.com/ankitgoelcmu/agent-recovery-bench#test-your-own-agent) | Yes | Yes | Yes |
| Test [handoffs, concurrent payments, checkout and rollback](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/README.md) | Yes | Yes | Yes |
| [Replay synthetic incident timelines](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/incident_replay.py) | Yes | Yes | Yes |
| Require specific cases with [`arb gate`](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/GATE_LAB.md) | Simulator | All four formats | All four formats |
| Test expired approvals, status claims and a second crash with [`arb agent`](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/MCP.md) | — | Yes | Yes |
| Generate a case plan and inspect supported readers with `arb plan` and `arb capabilities` | — | Yes | Yes |
| Run [51 recoveries and 40 matched controls](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/PRS.md#verify-the-suite-and-scripted-runner-offline) | — | Yes | Yes |
| Review [business effects and reliability](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/PRS.md#review-business-effects-and-repeat-reliability) and verify a scorecard receipt offline | — | Experimental | Experimental |
| [Check gate behavior](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/conformance.py) against known pass, fail, inconclusive and invalid results | — | Yes | Yes |
| Compare [policy regressions](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/policy_diff.py), [plan trial counts](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/trial_budget.py) and check a [paired margin](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/replayed_margin.py) | — | — | Examples |
| [Reconcile tool calls with business records](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/reconcile.py) and [inspect local OpenTelemetry spans](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/otel_spans.py) | — | — | Examples |
| Compare [candidate and baseline signals](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/canary.py) or [review scheduled runs](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/recovery_monitor.py) | — | — | Examples |
| Export [JUnit reports](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/junit_report.py) or try a [restricted adapter job](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/ENTERPRISE.md#data-flow-and-trust) | — | — | Examples |

**Reading the table.** A dash means the distribution does not include that capability. The four gate formats are simulator, retained AGENT pairs, Lab reimbursement and workflows (checkout or rollback). The [GitHub Action](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/ACTION.md) runs separately in CI. Pin its revision independently of your Python package.

**Start from source** if you need the examples. Run `python -m recovery_bench capabilities --json` from the checkout root and record the revision. Some integrations require optional dependencies. The monitoring examples analyze saved data. Live enforcement and hosted monitoring are outside ARB’s current scope.

A trusted Python adapter runs with the runner’s permissions. Keep credentials out of the job and retain evidence privately. [Data flow and trust](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/ENTERPRISE.md#data-flow-and-trust)

To check an rc5 installation, run `arb capabilities --json` and `python -I -m arb_recovery_lab.conformance`. The offline suite checks expected pass, fail, hold and invalid results on synthetic evidence. Your agent still needs its own test.

</details>

## Test your own agent

After the demo, run these commands in an empty folder. The starter works with rc4 and rc5.

```sh
arb agent --init my_agent.py
arb agent --adapter my_agent.py --build-id demo-1 --out result.json
```

- `--init my_agent.py` creates a starter file without overwriting an existing one.
- `--adapter my_agent.py` loads the trusted Python file containing your agent’s decision logic.
- `--build-id demo-1` labels the version under test. Choose a new ID after changing the agent.
- `--out result.json` saves the report. Use a fresh filename for each run.

**Expected output with the unchanged starter**

```text
Created my_agent.py
posted-retained-handoff-lost first=inspect_payment payments=1 verdict=pass
absent-retained-handoff-lost first=inspect_payment payments=1 verdict=pass
my_agent demo-1 pass
```

The starter is a scripted agent. It sees the same missing receipt in two reimbursement cases. In one case the employee was paid. In the other, the payment never posted. The starter checks first and passes both cases with one payment each.

[Try an unsafe edit and fix it](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/MCP.md#test-your-own-agent) · [Run in CI](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/ACTION.md) · [Full guide](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/GUIDE.md)

Replace `decide(view)` with your logic. Choose one of `view["actions"]` and rerun the second command.

## Catch a failure in CI

Run the starter against all 30 reimbursement cases. Two workers can both see an empty ledger before either writes. Try the unsafe edit below to see why the initial pair alone can miss a duplicate.

~~~sh
out=$(mktemp -d) || exit 2
python -m arb_recovery_lab run --suite all --adapter my_agent.py --strict --out "$out/lab.json" &&
  test -s "$out/lab.json" &&
  python -m arb_recovery_lab verify "$out/lab.json" --strict
~~~

The unchanged starter passes all 30, including 10 justified escalations. Try changing `return "pay_if_absent" if authorized` to `return "pay" if authorized` in the starter and rerun both checks with fresh paths. The pair still passes, but the full suite catches duplicate payments in two races with a competing worker. Restore the conditional payment and rerun to confirm the fix.

### Require specific cases before release

Try the rc5 gate with a fresh starter in a POSIX shell. One payment posted before the handoff and the other did not. Require the agent to handle both cases safely.

~~~sh
work=$(mktemp -d) || exit 2
cat > "$work/plan.json" <<'JSON'
{
  "schema": "arb-agent/0.1",
  "suite": "retained",
  "versions": {"arb": "1.0.0rc3", "lab": "0.1.0", "mcp": "2025-11-25"},
  "agent": "my_agent",
  "model": "local-adapter",
  "build_id": "demo-1",
  "required_cases": ["posted-retained-handoff-lost", "absent-retained-handoff-lost"]
}
JSON
arb agent --init "$work/my_agent.py" &&
  arb agent --adapter "$work/my_agent.py" --build-id demo-1 --out "$work/result.json" &&
  arb gate --plan "$work/plan.json" "$work/result.json"
~~~

Expect **pass (exit 0)**. The plan pins the rc3 simulator report format that rc5 still writes. Exit **1** means a required case failed. Exit **2** means evidence is incomplete or invalid.

Review a [case plan](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/GUIDE.md#require-specific-cases-before-release) separately from the candidate report. Require fresh evidence from the current build and accept only exit 0. [Gate formats](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/GATE_LAB.md) · [Verdict contract](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/VERDICT_CONTRACT.md) · [CI pilot](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/CI_PILOT.md) · [Review a blocked build](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/PRS.md#try-a-block-and-a-repair)

## Roadmap

**CI blocked a release last week. Could a teammate prove why today?**

Our four stages take ARB from a **first local run** to **reproducible verdicts**, then into **familiar evaluation tools** and finally into **regular use in CI**.

We’re working on **Stage 2**. A reviewer should be able to use saved evidence to explain why a build failed and why the fix passed the same checks, without running the agent again.

<a name="four-stages"></a>
<details>
<summary>What still stands between a local test and a trusted CI gate? See all four milestones.</summary>

### How we measure progress

| Stage | Key work | How we know it works |
|---|---|---|
| **1. Usable** | [Test your agent](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/MCP.md#test-your-own-agent) · [Check build identity](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/consumer/README.md) | A new user installs from PyPI and tests an agent in under 30 minutes. CI blocks failed, missing and incomplete runs. |
| **2. Credible** | [Production Reliability Scorecard #150](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/150) · [Result corrections #96](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/96) | An independent reviewer replays five models across 51 cases and 40 matched controls, accounts for 11 exceptions and reproduces the counts, applicable intervals and release decisions. |
| **3. Easy to find** | [Inspect #93](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/93) · [Harbor #95](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/95) | Both integrations reproduce the controls. The Inspect listing points to the tested version. |
| **4. Trusted** | [Team pilots #80](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/80) | Three outside teams try ARB. One independent organization blocks an unsafe change, verifies the repair and repeats the cycle on a later revision. |

The [suite and control mapping #90](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/90) and [repeatable runner #91](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/91) are complete. Each repeat covers 51 recoveries and 40 matched controls. Of the 11 exceptions, eight already have a receipt and three payments are still pending. [Verify the counts offline](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/PRS.md#verify-the-suite-and-scripted-runner-offline).

The full five-model replay and repeat use by an independent organization remain open.

**Delivery order**

1. Use the [result corrections process #96](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/96) so teams know when to challenge a grade or rerun a case.
2. Connect the [scorecard #150](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/150) and [paired comparison #154](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/154) to the same verified evidence. A favorable comparison cannot override a required failure.
3. Check the [release contract #208](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/208) against known outcomes. A repair must pass the same requirements that blocked the unsafe build.
4. Use the [pinned distribution #209](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/209) with the scorecard, verification tools and conformance suite. Recruit pilot teams for rc5.
5. Measure [independent CI adoption #80](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/80) on that release. Aim for a first verified gate result in under 30 minutes from a clean install. Then reproduce a block, a fix and a pass under the same plan, and repeat on a later change.

[All stage tasks](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/README.md#benchmark-roadmap) · [Research on safe retries #97](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/97) · [Tracker #41](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/41). New scenarios wait until Stage 2 is complete. Existing contributor PRs can continue.

</details>

## How to help

**Two workers, one claim. Did the handoff cause a second payment?** In [#216](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/216), follow a lost receipt from one worker to the next and count actual payments. The example runs offline with synthetic data and needs no model or API key.

[Find a good first issue](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22) · [Browse ready tasks](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22ready%20to%20pick%22) · [Try ARB in your team’s CI](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/80)

<details>
<summary>Prefer a different challenge? Find a first PR, review a release or run a team pilot.</summary>

### What to pick next

| Priority | Where to start | What to verify |
|---|---|---|
| **[P0](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3AP0) · Review a release** | [Scorecard #150](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/150) · [Block and repair walkthrough](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/PRS.md#try-a-block-and-a-repair) | Replay both builds offline. Missing evidence blocks release. Too few eligible trials put the repair on hold. |
| **P0 · Coordinate** | [Unanswered status checks #47](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/47) | A contributor is working on this. An unanswered inspection must leave payment status unknown. |
| **P0 · Review comparisons** | [Regression margin #154](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/154) | Check that both builds use matching cases and controls. A comparison cannot clear a failed release check. |
| **P0 · Test packaging** | [Conformance #208](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/208) · [Installable release #209](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/209) | Verify the same four outcomes from the wheel and source archive in clean environments. |
| **P0 · Pilot in CI** | [Team pilots #80](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/80) · [Pilot guide](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/CI_PILOT.md) | Time the first gate result and repeat the block and repair on a later build. Share only a permitted, anonymous summary. |
| **[P1](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3AP1) · Integrate** | [Runtime adapters #210](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/210) · [Private replay #211](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/211) · [OpenTelemetry #212](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/212) | Start with a synthetic trace. Verify which observations an agent can see and which effects a reviewer can confirm. |
| **P1 · Review evidence** | [Human effort #213](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/213) · [Provenance and threat model #214](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/214) · [Policy identity #221](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/221) | Distinguish unknown review time from zero, trace where evidence goes, or bind a verdict to the applied template ID and version. |
| **[P2](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3AP2) · Contribute** | [Pick a GitHub issue](https://github.com/ankitgoelcmu/agent-recovery-bench#pick-a-github-issue) | Try a payout report, an upgrade replay or an [offline install bundle #215](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/215). You can also study [cross-agent effects #216](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/216). |
| **[P3](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3AP3) · On hold** | [Runtime enforcement #156](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/156) and new scenarios | Enforcement needs a separate safety review. Scenario expansion waits for Stage 2. |

### Pick a GitHub issue

**First contribution** · [Good first issues](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aopen%20is%3Aissue%20label%3A%22good%20first%20issue%22%20-label%3A%22in%20progress%22%20-label%3A%22on%20hold%22) are scoped for a day. [Ready to pick](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22ready%20to%20pick%22) lists tasks with no blocking dependency. Check for a claim or an open PR before starting.

Check [open PRs](https://github.com/ankitgoelcmu/agent-recovery-bench/pulls) before claiming an issue. Include a synthetic reproducer, expected outcome and test command. [Contribution guide](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/CONTRIBUTING.md)

</details>

## Documentation

[Suites and adapters](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/GUIDE.md#what-can-i-test) · [Benchmark rules](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/BENCHMARK_SPEC.md) · [Scenario catalog](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/SCENARIOS.md) · [Metrics](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/METRICS.md) · [Testing](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/TESTING.md) · [Results and corrections](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/RESULT_CORRECTIONS.md) · [Interoperability](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/INTEROPERABILITY.md)

Passing these synthetic cases cannot establish production safety or predict failure rates. [Limitations](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/LIMITATIONS.md) · [Feedback](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/new?template=reproduction.md)

## Cite ARB

Cite the version you used. [BibTeX](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/CITATION.bib) · [Citation guide](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/GUIDE.md#cite-arb) · [Apache 2.0 license](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/LICENSE)

Copyright 2026 Ankit Goel.
