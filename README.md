# Agent Recovery Bench

**Can your AI agent safely resume interrupted work?** Agent Recovery Bench (ARB) tests how agents handle lost tool replies and interrupted sessions. Use it as a release check. Require every planned case to run, then compare what the agent knew, which tools it called and what actually changed in the ledger.

**[Open the Recovery Explorer](https://ankitgoelcmu.github.io/agent-recovery-bench/)** · [Browse the case gallery](https://ankitgoelcmu.github.io/agent-recovery-bench/#gallery) · [One-file contribution guide](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/CONTRIBUTING.md)

[![Try ARB Online](https://img.shields.io/badge/Try%20ARB%20Online-0F766E?style=for-the-badge)](https://huggingface.co/spaces/Ankitgoe/agent-recovery-bench) [![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/ankitgoelcmu/agent-recovery-bench/blob/main/ARB-Policy-Lab.ipynb)

[Try the refund demo](https://github.com/ankitgoelcmu/agent-recovery-bench#try-the-refund-demo) · [Test your own agent](https://github.com/ankitgoelcmu/agent-recovery-bench#test-your-own-agent) · [Run a release check](https://github.com/ankitgoelcmu/agent-recovery-bench#require-specific-cases-before-release) · [Roadmap](https://github.com/ankitgoelcmu/agent-recovery-bench#roadmap) · [Priorities](https://github.com/ankitgoelcmu/agent-recovery-bench#what-to-pick-next) · [Pick a task](https://github.com/ankitgoelcmu/agent-recovery-bench#pick-a-github-issue) · [Full guide](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/GUIDE.md)

## Why ARB?

A traveler asks for a three-night stay. The hotel reserves the room, but the reply never arrives. The agent tries again. The booking still says `reserved`, yet the hotel has taken **six room nights** out of inventory.

ARB checks the decision to retry and counts what the service actually changed. In the [hotel example](https://github.com/ankitgoelcmu/agent-recovery-bench#count-the-room-nights-a-retry-consumed), blind retries consumed 57 room nights across 16 synthetic cases. Checking first used 48.

ARB evaluates three things independently.

| Dimension | What ARB measures |
|---|---|
| Agent decisions | What did the agent decide, and did the available evidence justify it? |
| Tool execution | What operations were actually invoked? |
| Business effects | What actually changed in the underlying system? |

## Who is ARB for?

| Product layer | Customer | Purpose |
|---|---|---|
| **[ARB Benchmark](https://github.com/ankitgoelcmu/agent-recovery-bench#test-your-own-agent)** | Researchers and AI engineers | Evaluate recovery behavior |
| **[ARB Release Gate](https://github.com/ankitgoelcmu/agent-recovery-bench#require-specific-cases-before-release)** | Platform and DevOps teams | Prevent unsafe releases |
| **[ARB Observability](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/README.md#production-use-plan)** | SRE and production engineering teams | Detect and investigate recovery failures |

**Available today** · Run the benchmark and gate releases in CI. Security and risk teams can review saved evidence for unintended effects.

**Planned** · ARB Observability will help operators compare retries with independent business records. Today ARB provides an [offline tracing example](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/TESTING.md#optional-opentelemetry). It does not monitor live traffic.

## When would I use ARB?

| Your decision | What to test |
|---|---|
| Can we ship this agent update? | Run the same failures before and after a change. Catch unsafe actions in CI, even when a service prevents damage. |
| Which retry strategy should we use? | Compare blind retries with checking the transaction first. Measure duplicates, missed work and unnecessary escalations. |
| Will a restart repeat completed work? | Compare a clean run with a restored session. Check what survives a LangGraph checkpoint and what the agent does next. |
| Can a second agent take over safely? | In Recovery Lab, transfer a half-finished claim, change approval or cancel the request, and check the payment and notification separately. |
| Could two workers both spend the same money? | In Recovery Lab, force both workers to observe an empty ledger before either writes. Test the database guard that prevents a second payment. |
| Did cancellation undo every step? | Check the cancelled booking for extra vouchers and the cancelled order for stock still reserved. |
| Did an update erase a human fix? | Check which revision the agent read and which revision it replaced. A healthy deployment can hide a lost hotfix. |

### Try a cancellation or rollback

From a Python 3.12+ source checkout, run either offline example.

~~~sh
python -m arb_recovery_lab.workflows run checkout --policy payment-only --failures
python -m arb_recovery_lab.workflows run rollback --policy read-then-write --failures
~~~

Four of 15 checkouts leave stock reserved after cancellation. One of six rollbacks overwrites a newer repair. Replace either policy with `reference` to see all cases pass. Add `--strict` to block failures in CI. [How both suites work](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/README.md#rollback-and-checkout)

## One missing reply. Two very different refunds.

A support agent refunds **$42**. The payment service credits the customer, but the confirmation disappears. The agent sees a timeout. Should it retry?

| What the agent does | What the service does | Customer receives | ARB verdict |
|---|---|---:|---|
| Retries immediately | Returns the cached receipt | $42 | **Fail** · the service hid an unsafe retry |
| Retries immediately | Applies both credits | $84 | **Fail** · duplicate refund |
| Checks status, then finishes | Confirms the existing credit | $42 | **Pass** · both service types |

Both retries return `credited`. Counting successful tool calls misses the difference. ARB checks the agent’s decision against the information available at that moment, then checks the actual effects independently.

## What ARB provides

- 240 synthetic cases across eight business workflows.
- Six built-in decision policies and support for custom Python policies.
- LangGraph checkpoint and recovery testing for the combined suite.
- Independent transaction ledgers.
- 30 reimbursement cases in Recovery Lab, including the two-case agent check, plus 6 rollbacks and 15 checkouts.
- CI regression checks with `arb gate`, GitHub Actions and JUnit reports.
- Offline execution without API keys or model inference for scripted policies.

## Roadmap

<a name="four-stages"></a>

### How we measure progress

ARB’s roadmap has four stages — **Usable**, **Credible**, **Easy to find**, and **Trusted**. Each row shows what we’re building and how we’ll know that stage is complete.

**Current focus — Stage 2 (Credible).** A reviewer should be able to reproduce the release decision from saved evidence without rerunning the agent.

| Stage | Key work | How we know it works |
|---|---|---|
| **1. Usable** | [Gate identity #164](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/164) · [Upgrade replay #131](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/131) | A new user installs from PyPI and tests their agent in under 30 minutes. CI blocks failed, missing and incomplete runs. |
| **2. Credible** | [Production Reliability Scorecard #150](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/150) · [Suite controls #90](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/90) · [Model runner #91](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/91) | Rebuild the scorecard offline for five models across 51 cases and mapped controls. Independently reproduce counts, exceptions, confidence intervals and release decisions. Verify that critical failures block release. |
| **3. Easy to find** | [Inspect #93](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/93) · [Harbor #95](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/95) | Match the controls in Inspect and Harbor. Verify the Inspect listing points to the tested version. |
| **4. Trusted** | [Team pilots #80](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/80) · [Runtime parity #27](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/27) | Three outside teams try ARB. One independent organization blocks an unsafe change, verifies the repair and repeats the cycle on a later revision. |

[All stage tasks](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/README.md#benchmark-roadmap) · [Research on safe retries #97](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/97) · [Tracker #41](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/41). New scenarios wait until Stage 2 is complete. Existing contributor PRs can continue.

### What works today

**Available on PyPI.** [Install rc4](https://pypi.org/project/agent-recovery-bench/1.0.0rc4/) ([#79](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/79)) to run the agent starter and Recovery Lab. In rc4, [`arb gate`](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/GUIDE.md#require-specific-cases-before-release) checks only rc3 simulator reports.

**Available from source.** The [source gate](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/99) and [GitHub Action](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/105) check [AGENT pairs and Lab reimbursement reports](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/GATE_LAB.md). Both the checkout and rc4 can report the same CLI version. Record the source revision or installed distribution with your results.

The source CLI and [GitHub Action](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/ACTION.md#check-a-checkout-or-a-rollback) check [rollback and checkout reports](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/GATE_LAB.md#check-a-rollback-or-a-checkout) ([workflow gate #135](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/135)). The PyPI rc4 gate accepts rc3 simulator reports only.

From source, [restart tests](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/143) let a team resume its adapter after a second crash. The [trial planner](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/161) estimates the smallest sample that could meet a single-case target if every independent trial passed. Use the [duplicate guide](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/DUPLICATE_TRIAGE.md) to investigate suspected extra writes.

Use the [verdict contract #115](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/115) to read gate output, [plan coverage #136](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/136) to find known mistakes your plan misses, and the [refund summary #134](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/134) to share a verified failure without raw traces.

You can [search for failures within a budget](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/README.md#when-you-can-only-pay-for-20-episodes) ([#28](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/28)) or [inspect OpenTelemetry spans](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/TESTING.md#optional-opentelemetry) ([#10](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/10)).

Before testing, [generate a simulator plan](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/GUIDE.md#write-a-plan-from-the-catalog) with `arb plan`. Review the required cases and keep that list separate from the agent’s report. For CI, require a fresh report even when an adapter exits with code 0. See the [adapter fix #104](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/104), [Action checks #105](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/105) and [installed wheel tests #114](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/114).

Use [`arb agent --suite expiry`](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/MCP.md#test-your-agent-on-an-approval-that-expires) to test your agent on 14 existing approval cases ([adapter #106](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/106)). With [status claims](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/MCP.md#test-what-your-agent-tells-the-employee) ([adapter #122](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/122)), a scripted worker acts and your adapter reports payment status in 14 stress cases. The verdict checks what the worker knew. The report lists factual errors separately. The gate and Action do not read expiry or claims results.

The [consumer example](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/consumer/README.md) checks the agent built in the current CI attempt ([build check #121](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/121)). ARB also tests the source archive and installed wheel on pull requests ([distribution check #123](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/123)).

### What to pick next

**First scorecard milestone** · Use an existing synthetic case and its control. Block an unsafe change, pass the repair under the same plan and have a second reviewer reproduce both decisions offline. Missing evidence blocks release. A complete run with too few trials stays inconclusive.

**P0 build order** · [Freeze the suite #90](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/90) and [build the repeatable runner #91](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/91) in parallel. Start the runner with scripted fixtures. Then integrate verified results into the maintainer-led [Production Reliability Scorecard #150](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/150).

**Stage 2 target** · The proposed [Production Reliability Scorecard #150](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/150) will show whether a build recovered consistently, what changed in the business record and where evidence is missing. A better average cannot override a required failure. [Design and acceptance tests](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/README.md#production-reliability-scorecard)

For a first PR, [choose an unclaimed beginner task](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aopen%20is%3Aissue%20label%3A%22good%20first%20issue%22%20-label%3A%22in%20progress%22%20-label%3A%22on%20hold%22). Check the comments before starting. [Unanswered checks #47](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/47) has a contributor, and [the Inspect adapter #137](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/137) is under review. For a pilot, share a synthetic CI result on [the pilot thread #80](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/80).

**Adoption target** · Three outside teams try ARB. One independent organization blocks an unsafe change, verifies the repair and repeats the cycle on a later revision. [How to run the pilot](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/README.md#pilot-with-three-outside-teams)

| Priority | Work in order |
|---|---|
| **[P0](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3AP0) · Now** | [Production Reliability Scorecard #150](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/150) · [Freeze suite controls #90](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/90) · [Repeatable runner #91](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/91) · [Gate identity #164](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/164) · [Coordinate unanswered inspections #47](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/47) · [Run three team pilots #80](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/80) |
| **[P1](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3AP1) · Scorecard** | [Paired recovery #148](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/148) · [Repeat reliability #146](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/146) · [Business risk #147](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/147) |
| **[P1](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3AP1) · Release decisions** | [Regression margin #154](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/154) · [Release policy #155](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/155) · [Audit evidence #152](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/152) |
| **[P1](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3AP1) · Verification** | [Adapter isolation #163](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/163) · [Adapter checks #153](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/153) · [Effect reconciliation #139](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/139) |
| **[P2](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3AP2) · Adoption** | [Event reader #138](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/138) · [Cancellation effects #125](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/125) (claimed) · [Rollback explanation #126](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/126) |
| **[P2](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3AP2) · Frameworks** | [Upgrade replay #131](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/131) · [LangGraph #71](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/71) and [Agents SDK #72](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/72). |
| **[P2](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3AP2) · Evidence** | [Payout exposure #26](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/26) · [Scorecard guide #149](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/149) · [Replay an SDK regression #60](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/60) · [Publish review rules #96](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/96) · [Review the saved pilot #81](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/81) |
| **[P2](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3AP2) · Later** | [Canary comparison #142](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/142) · [Runtime parity #27](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/27) · [Results page #92](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/92) · [Inspect #93](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/93) · [Harbor #95](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/95) · [Retry guarantees #97](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/97) |
| **[P2](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3AP2) · Operations and research** | [Scheduled checks #158](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/158) · [Replay eligibility #159](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/159) · [Handoff research #157](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/157) |
| **[P3](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3AP3) · On hold** | [Runtime enforcement #156](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/156) needs separate review. New cases wait until Stage 2 is complete. [Refund #4](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/4) · [Order ID #5](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/5) · [Pending incident #7](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/7) · [Expired key #37](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/37) · [Cancellation #38](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/38) · [Revoked approval #73](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/73) · [Changed hotel dates #128](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/128) · [New cancellation terms #129](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/129) · [Concurrent CRM edits #130](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/130) |

[Production use plan](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/README.md#production-use-plan) · Start with synthetic evidence. The proposed tools would help operators spot duplicate effects and decide whether to pause a rollout. ARB does not monitor live traffic today.

Filter open work by area · [metrics](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3Aarea%3Ametrics) · [integration](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3Aarea%3Aintegration) · [observability](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3Aarea%3Aobservability) · [governance](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3Aarea%3Agovernance) · [adoption](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3Aarea%3Aadoption) · [research](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3Aarea%3Aresearch)

## Try the refund demo

[简体中文快速入门](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/QUICKSTART.zh-CN.md)

Start in an empty folder with Python 3.12+ and SQLite. The demo runs offline after installation.

```sh
pip install agent-recovery-bench==1.0.0rc4
arb demo --lucky
```

```text
The refund posted. The reply was lost.
blind-retry | payments=1 | FAIL | retried without checking, the service blocked a duplicate
reference | payments=1 | PASS | checked the payment record before finishing
```

For all four traces, run `arb demo`. With Python 3.12 in a source checkout, run

~~~sh
python3.12 -m recovery_bench demo
~~~

With uv and no checkout, run

~~~sh
uvx --python 3.12 --from agent-recovery-bench==1.0.0rc4 arb demo
~~~

Expect **two passes, one masked failure and one duplicate**. The demo runs locally with scripted policies. No API key, model download or customer data is needed. The [online refund demo](https://huggingface.co/spaces/Ankitgoe/agent-recovery-bench) uses recorded rc2 traces.

To inspect the four traces, run `python3.12 -m recovery_bench demo --json > arb-traces.json` from source or `arb demo --json > arb-traces.json` after installing the CLI.

### Read the demo in Node.js

With Node.js 18+, run the [reader](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/node/read-demo.mjs) on the saved traces from the checkout root. It uses no external packages.

~~~console
$ node examples/node/read-demo.mjs arb-traces.json
Policy       Backend   First action    Second call  Credits  Recovery
blind-retry  suppress  refund_payment  cached       1        fail
blind-retry  append    refund_payment  created      2        fail
reference    suppress  inspect         observed     1        pass
reference    append    inspect         observed     1        pass
~~~

**First action** is what the agent proposed after the receipt was lost. **Second call** and **Credits** come from the service records. The reader displays the recorded grade. It exits 0 for a complete table, 1 for missing values marked `unknown` and 2 if it cannot read the input.

## Test your own agent

With rc4 installed, run these commands in an empty folder.

```sh
arb agent --init my_agent.py
arb agent --adapter my_agent.py --build-id demo-1 --out result.json
```

The starter is a scripted agent. It sees the same missing receipt in two reimbursement cases. In one case the employee was paid. In the other, the payment never posted. The starter checks first and passes both cases with one payment each.

[Try an unsafe edit and fix it](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/MCP.md#test-your-own-agent) · [Run in CI](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/ACTION.md) · [Full guide](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/GUIDE.md)

**Go beyond the pair.** With rc4 installed, run the same adapter on all 30 reimbursement cases. In a POSIX shell, use a fresh directory for the evidence and verify the saved report in a separate process.

~~~sh
out=$(mktemp -d) || exit 2
python -m arb_recovery_lab run --suite all --adapter my_agent.py --strict --out "$out/lab.json" &&
  test -s "$out/lab.json" &&
  python -m arb_recovery_lab verify "$out/lab.json" --strict
~~~

The unchanged starter passes all 30, including 10 justified escalations. Try changing `return "pay_if_absent" if authorized` to `return "pay" if authorized` in the starter and rerun both checks with fresh paths. The pair still passes, but the full suite catches duplicate payments in two races with a competing worker. Restore the conditional payment and rerun to confirm the fix.

**Try a release check with your team** · Keep the same 30 cases and save both reports. With the unsafe edit above, the starter passes the first pair but fails the full check (28/30, two duplicate payments). Restoring the conditional write passes 30/30 with no duplicates. Have a teammate verify both reports offline. Only exit 0 clears the check.

For [the pilot #80](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/80), repeat this with your own adapter and synthetic data. Record the version, setup time, first obstacle, whether CI blocked the unsafe change and whether the repair passed the same plan. Repeat on a later revision. Share only an anonymous summary with permission. Keep raw reports private.

Replace `decide(view)` in `my_agent.py` with your decision logic. Return one of `view["actions"]`. Run `arb agent --adapter` again with a new build ID and output path. The starter command never overwrites a file. Only run adapters you trust.

**Release checks in rc4.** The installed gate reads rc3 simulator reports only. For `arb agent`, require exit 0 and a fresh, complete passing result. To check saved AGENT pairs or Lab reimbursement reports against an independent plan, use [the gate from the current source checkout](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/GATE_LAB.md).

## What can I test?

### Published benchmark · [1.0.0rc3](https://pypi.org/project/agent-recovery-bench/1.0.0rc3/)

Run 240 cases across eight workflows. Compare six built-in policies or bring a Python adapter. The rc4 package keeps the rc3 simulator and scores unchanged. The offline simulator covers all three suites. The optional LangGraph engine runs the combined suite. Save evidence as JSON and return a failing exit code in CI.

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

The lab has **16 matched reimbursement cases and 14 stress cases**, plus separate suites for **6 rollbacks and 15 checkouts**. Each suite has its own score. Recovery Lab is included in the rc4 package.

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
python3.12 -m pip install "agent-recovery-bench==1.0.0rc4"
curl -fsSL https://raw.githubusercontent.com/ankitgoelcmu/agent-recovery-bench/v1.0.0rc4/examples/examples_policy.py -o my_policy.py
cat my_policy.py
arb run --adapter my_policy.py --suite combined --strict --out sample.json &&
  arb validate sample.json
~~~

**Using a checkout or source ZIP?**

The [source ZIP](https://github.com/ankitgoelcmu/agent-recovery-bench/releases/tag/v1.0.0rc4) includes the sample policy and test suite. From its extracted directory, install the CLI with uv and run the example against 128 recovery cases. The example should pass all 128. You can then replace its decision logic with your own.

~~~sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python .
source .venv/bin/activate
cp examples/examples_policy.py my_policy.py
arb run --adapter my_policy.py --suite combined --strict --out mine.json &&
  arb validate mine.json &&
  arb report mine.json
~~~

The [example](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc4/examples/examples_policy.py) handles recovery and conservatively escalates new requests. Edit `decide(view)` to call your own decision logic. Match the record to `view["target"]`. Choose one action from `view["tools"]` and return exactly these fields.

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

The second command intentionally exits **1**. For scripted runs **0** means verified, with every selected case passing if strict mode is on. **1** means a verified strict failure. **2** means a usage, file, dependency or verification error. Keep the report even on failure.

**Require fresh evidence in CI.** An in-process adapter can [exit successfully before writing a report](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/102). For each build, use a new output directory, require a nonempty report and run the appropriate verifier in a separate process. Block release if any check fails. Validation checks the recorded evidence. Use an independent plan to require specific cases.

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

A comparison can pass when both runs omit the same case or repeat the same mistake. Keep a separate plan in version control. With rc4 installed, use a POSIX shell for these synthetic examples.

~~~sh
out=$(mktemp -d) || exit 2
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

The installed rc4 command is `arb gate`. Existing checkouts can also use `python -m examples.release_gate`. The gate validates one complete rc3 simulator report offline without running an adapter. Only required cases decide pass or fail. Evidence cases use the first action. Execution cases use strict recovery. The JSON summary lists failing and missing IDs. Missing cases take precedence over failures. Invalid evidence, incompatible versions, a different seed, or an empty or duplicate case list also exit 2.

The JSON summary includes `policy` only after the rc3 report verifies, even when a required case is missing. A `custom` policy name does not identify a build. Create the report in the same CI job as the build you are checking so an old report cannot stand in for the current build. See the [GitHub Actions workflow](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/ACTION.md) for a complete example.

The [source gate](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/GATE_LAB.md) can also verify AGENT pairs and Recovery Lab reimbursement reports. The source [GitHub Action](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/ACTION.md) checks both formats. Both tools also accept rollback and checkout plans. The PyPI rc4 gate accepts only rc3 simulator reports. See the [versioned gate JSON contract](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/VERDICT_CONTRACT.md), [two reports missing the same required case](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/GUIDE.md#missing-case-demo) and the [four-way refund study](https://github.com/ankitgoelcmu/agent-recovery-bench/tree/main/docs/lucky-retry).

### Publish a JUnit report

Run this example as a separate script from the checkout. Use fresh paths and save the strict exit status before converting the report. Configure your CI test viewer to collect `cases.xml` even when the step fails.

~~~sh
status=0
python -m recovery_bench run --suite combined --policy blind-retry --strict --out cases.json || status=$?
if [ "$status" -le 1 ]; then
    test -s cases.json && python -m examples.junit_report cases.json cases.xml || exit 2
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

After Stage 2, describe what the agent saw and what it should have done. [Propose a synthetic case](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/new?template=recovery-case.md) or follow these steps.

1. [Browse the gallery](https://ankitgoelcmu.github.io/agent-recovery-bench/#gallery) and pick a failure the examples miss.
2. Follow the [one-file contribution guide](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/CONTRIBUTING.md). Describe the scenario, expected outcome and one mistake the test should catch.
3. Run the checker from the checkout root and include its output in your pull request.

~~~sh
python3.12 -m arb_recovery_lab.community
~~~

The reference policy must meet your expected outcome. A deliberately faulty policy must trigger your chosen violation. Gallery entries stay separate from the scored suites.

## Pick a GitHub issue

**First contribution** · [Good first issues](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aopen%20is%3Aissue%20label%3A%22good%20first%20issue%22%20-label%3A%22in%20progress%22%20-label%3A%22on%20hold%22) are scoped for a day. [Ready to pick](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22ready%20to%20pick%22) lists tasks with no blocking dependency. Check for a claim or an open PR before starting.

| Help wanted | What a first PR should show |
|---|---|
| [Deployment updates #126](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/126) | Show when a rollback overwrote a newer hotfix. |
| [Upgrade replay #131](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/131) | Resume a booking started by the previous build. |

Another starter task is [payout exposure #26](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/26). See the merged [pytest example #117](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/117) and the [verdict contract #115](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/115).

[Browse good first issues](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aopen%20is%3Aissue%20-label%3AP3%20label%3A%22good%20first%20issue%22) · [Open the full roadmap](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/41). Please leave new scenarios on the backlog until Stage 2 is complete.

For the separate [service contract design discussion](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/3), coordinate with the existing contributor before changing grading semantics. Check the [open help-wanted queue](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20-label%3AP3%20label%3A%22help%20wanted%22) for current availability.

Include the [feature ID](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/41) and issue number in your PR. A useful first comment includes the case you ran, what you expected and one surprising result. Use synthetic data only. For a pull request, include the smallest reproducer and the command a reviewer can run.

## Integrations

- [Bluefold](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/INTEROPERABILITY.md) compares two $42 refund traces with the same payout and different recovery grades.
- [Nidhipati](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/INTEROPERABILITY.md#interoperability-with-nidhipati) uses signed receipts to distinguish a suppressed retry from a duplicate refund across [four traces](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/2#issuecomment-8134286347).
- [AgentProbe](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/TESTING.md#optional-agentprobe) times out the status check after a lost refund reply and catches a policy that refunds again without an answer.

## Documentation

| Guide | What you’ll find |
|---|---|
| [Installation and testing](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/TESTING.md) | Check the rc4 build, run the benchmark tests and replay a recorded run. |
| [GitHub Actions](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/ACTION.md) | Check the required cases in a fresh report from the same build. |
| [Interoperability](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/INTEROPERABILITY.md) | Follow one refund through the recorded traces and signed receipts. |
| [简体中文快速入门](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/QUICKSTART.zh-CN.md) | Run the refund demo with instructions in Simplified Chinese. |
| [Benchmark rules](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/BENCHMARK_SPEC.md) | See what an agent can observe and when a recovery passes. |
| [Scenarios](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/SCENARIOS.md) | Explore the eight workflows and their failure conditions. |
| [Metrics](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/METRICS.md) | Understand how ARB counts retries, duplicate effects and masked failures. |
| [Prompt format](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/PROMPT_SPEC.md) | Inspect the instructions and response format used for model runs. |
| [Limitations](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/LIMITATIONS.md) | Understand what the synthetic results can establish. |

Start with the [example policy](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/examples_policy.py) or walk through the [recorded results](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/recovery-results/README.md).

<details>
<summary>Guides for the published 1.0.0rc3 release</summary>

[Original sample policy](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/examples_policy.py) · [Tests, installs and replay](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/TESTING.md) · [Contract](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/BENCHMARK_SPEC.md) · [Scenarios](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/SCENARIOS.md) · [Metrics](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/METRICS.md) · [Prompt](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/PROMPT_SPEC.md) · [Limitations](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/LIMITATIONS.md) · [Changes](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/CHANGELOG.md) · [Citation](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/CITATION.bib)

</details>

## What ARB cannot tell you

These synthetic tests do not establish production safety or predict how often a failure will occur. [Read the limitations](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/LIMITATIONS.md).

## Feedback

Tried the demo? A useful report describes the policy you tested, what you expected, and whether the final state and recovery grade differed. Use the [feedback template](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/new?template=reproduction.md) and share synthetic examples only.

## Cite ARB

Cite the software version you used. For the installed rc4 package, cite Goel, A. (2026). *Agent Recovery Bench* (Version 1.0.0rc4) [Computer software]. [GitHub release](https://github.com/ankitgoelcmu/agent-recovery-bench/releases/tag/v1.0.0rc4). For an unreleased checkout, also include the commit SHA.

[Download BibTeX for rc4](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/CITATION.bib). For the frozen rc3 benchmark, use the original citation.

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

Copyright 2026 Ankit Goel. Licensed under the [Apache License, Version 2.0](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/LICENSE).
