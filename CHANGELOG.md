# Changes

## Unreleased

- [Nitjsefnie](https://github.com/Nitjsefnie) added [offline setup checks](SUPPORT.md#check-the-setup-before-the-first-run) with `arb doctor --check` ([#251](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/251)). Advisories exit 0 by default. Add `--strict` to exit 1 on advice alone. Broken checks always exit 2.
- [Mehul-bisht-0](https://github.com/Mehul-bisht-0) added an optional [Inspect AI adapter](examples/inspect_arb/README.md) for the retained handoff pair ([#137](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/137)). The offline smoke test compares decisions, payments and verdicts with the direct runner and checks incomplete replies.
- [Nitjsefnie](https://github.com/Nitjsefnie) added an [adapter interface check](arb_recovery_lab/MCP.md#check-the-interface-before-the-first-run) with `arb agent --adapter my_agent.py --check` ([#252](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/252)). It uses one synthetic view and issues no grade.
- [Hamzaa6296](https://github.com/Hamzaa6296) added a [cancellation report](examples/cancellation_effects.py) that shows extra stock releases and vouchers after retries ([#168](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/168)). It validates the evidence before printing totals.
- [Nitjsefnie](https://github.com/Nitjsefnie) added [Markdown and HTML release summaries](arb_recovery_lab/PRS.md#put-the-decision-in-a-ticket-or-on-a-page) with `arb report --format markdown` and `--format html` ([#250](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/250)). The summaries show blockers, evidence gaps, coverage, digests and changes from a comparable baseline (#242, #243).
- `arb case new --from trace.json` [drafts a gallery case from a synthetic trace](docs/GUIDE.md#draft-a-gallery-case-from-a-trace-in-15-minutes), and `arb case check` plays it twice and lists what a person has to review ([#247](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/247)). Nothing registers the draft.
- [SuNeK9](https://github.com/SuNeK9) added [offline SVG verdict badges](docs/VERDICT_CONTRACT.md#publish-a-local-verdict-badge) with `arb badge` ([#249](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/249)).
- `python -m examples.policy_gallery` shows [example release policies](examples/RELEASE_REVIEW.md#start-from-a-policy-for-your-industry) for banking, healthcare, e-commerce, travel, IT operations and SaaS, each with a pinned identity, its prohibited effects and what the evidence cannot show ([#246](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/246)).
- `python -m examples.sarif_report` exports verified required failures as [SARIF 2.1.0](docs/GUIDE.md#export-failures-as-sarif), offline ([#248](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/248)). A finding has a location only from an explicit mapping, and a missing case is never a finding.
- `arb tools check refund_tool.py` checks [your own refund tool for duplicate refunds after a retry](arb_recovery_lab/README.md#check-your-own-refund-tool), one after the other and at the same time, and prints one rule for the agent. This is a local demo with three of the nine checks ([#269](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/269)).
- `python scripts/release_archive.py` prepares [the archive of a release](docs/GUIDE.md#archive-a-release) with a README and sorted checksums, and verifies a copy of it, offline ([#255](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/255)). The rc5 files are ready for a deposit. The tag and the released files are unchanged.
- The [GitHub Action](docs/ACTION.md) annotates each required case that failed with its reason, at most eight of them, and tells missing or invalid evidence and advisory cases apart ([#244](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/244)).
- An optional workflow keeps [one pull request comment](docs/ACTION.md#keep-one-comment-on-the-pull-request) with the current verdict, its blockers and a link to the run ([#245](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/245)). Late runs and comments by people are left alone. The action itself posts nothing.
- [Compatibility and deprecation](docs/COMPATIBILITY.md) lists which release reads which report and drafts a policy for breaking changes, with an upgrade checklist and a sample migration note ([#259](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/259)). No support window is set.
- An optional [A2A example](examples/agentbeats/README.md) plays the two retained handoff cases with the policy in a process of its own, compares each run with direct ARB and checks that a stale, repeated, simultaneous or foreign answer never pays ([#288](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/288)). It serves A2A 1.0 and the 0.3 client that AgentBeats pins. [In isolated containers](examples/agentbeats/README.md#in-isolated-containers) the participant cannot read the cases or reach an outside address, and delayed, dropped, duplicate, conflicting and malformed replies add no payment of their own. This is a local prototype: nothing is registered, and no published score changes.

## 1.0.0rc5 — 2026-12-30

- Verify a clean installation with `python -I -m arb_recovery_lab.conformance`. The packaged suite checks a repair, unauthorized writes, duplicate payments, insufficient trials and corrupt or missing evidence (#217, #219).
- Review [enterprise capabilities and trust boundaries](docs/ENTERPRISE.md) and follow the [result corrections process](docs/RESULT_CORRECTIONS.md) contributed by @CalibratedGhosts (#207).
- The installed gate adds retained AGENT, reimbursement, checkout and rollback readers. Inspect capabilities with `arb capabilities --json`. The rc3 simulator scoring, dataset and report versions stay frozen.
- Reject conflicting CLI inputs (#204). Compare independently replayed receipts using a predeclared margin and a separately supplied interval in the source example (#218). The comparison cannot authorize release.

- [Review business effects and repeat reliability](arb_recovery_lab/PRS.md#review-business-effects-and-repeat-reliability) in a v2 offline receipt (#150). This integrates @Nitjsefnie’s business-risk and repeat estimates (#179 and #180). Missing evidence blocks release, known violations remain visible and insufficient precision holds a build for review. The original receipt and rc3 formats are unchanged.

- Inspect local gate support with `arb capabilities --json` (#171).
- Generate the paired suite manifest with `python -m arb_recovery_lab.paired_suite --out manifest.json` (#172). It records 40 matched cases and 11 exceptions.
- [Replay a scripted scorecard](arb_recovery_lab/PRS.md) from a trusted plan and saved replies (#175). The runner and scorecard are included in rc5. They are separate from rc4 and the published simulator scores.
- [Review a release offline](examples/RELEASE_REVIEW.md) with a local simulator manifest, synthetic policy fixtures and an advisory paired comparison. [Plan a CI pilot](examples/CI_PILOT.md) with an independent team. The examples leave scoring and gate formats unchanged.

- An adapter that exits, also with status 0, leaves an unusable run: `arb run`, the Recovery Lab, its workflows and the sweep return 2 and leave no usable report ([#102](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/102)).
- [@Nitjsefnie](https://github.com/Nitjsefnie) added [adaptive fault search in #84](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/84) and [offline OpenTelemetry spans in #85](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/85). Search counts confirmation attempts against the budget. The spans separate the agent’s view from the actual effects.
- `arb plan --workflow refund --suite combined --out plan.json` writes a [release plan from the case catalog](docs/GUIDE.md#write-a-plan-from-the-catalog) for simulator reports, with no report as input ([#109](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/109)).
- `arb agent --suite expiry --adapter worker.py` runs a team's own agent through [every case of the approval expiry example](arb_recovery_lab/MCP.md#test-your-agent-on-an-approval-that-expires) with its original grader ([#87](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/87)). The retained pair stays the default.
- `arb agent --suite claims --adapter speaker.py` checks [what a team's own agent tells the employee](arb_recovery_lab/MCP.md#test-what-your-agent-tells-the-employee) with the original check of the status claims example ([#88](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/88)).
- [repeat_reliability.py](arb_recovery_lab/examples/repeat_reliability.py) shows [how far repeated trials can be trusted](arb_recovery_lab/ANALYTICS.md#say-how-far-the-repeats-can-be-trusted), with an interval for one case and for two builds on the same cases ([#146](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/146)).
- `arb agent --suite restart --adapter restarted.py` kills [a team's own agent while it refunds a cancelled order](arb_recovery_lab/MCP.md#test-your-agent-on-a-second-crash) and starts it again in a new process, with the grade of the restart example ([#89](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/89)).
- [#98](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/98) documents the [lucky retry study](https://github.com/ankitgoelcmu/agent-recovery-bench/tree/main/docs/lucky-retry). The question of when a service guarantee justifies a retry remains open in [#97](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/97). No grades or published results changed.
- [sdk_agent.py](arb_recovery_lab/examples/sdk_agent.py) lets [an OpenAI Agents SDK agent choose one tool per public view](arb_recovery_lab/MCP.md#let-an-openai-agents-sdk-agent-choose-the-next-tool) in the retained pair, offline and with a scripted model ([#72](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/72)).
- [CASCADE.md](arb_recovery_lab/CASCADE.md) is a research note on when existing traces show that a failure spread across a handoff, and when they do not ([#157](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/157)).
- [plan_coverage.py](arb_recovery_lab/examples/plan_coverage.py) shows [which built-in recovery mistakes a list of required cases misses](arb_recovery_lab/README.md#which-mistakes-would-your-list-of-cases-miss) ([#132](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/132)).
- [examples/reconcile.py](examples/reconcile.py) compares [observed calls with independent business records](docs/DUPLICATE_TRIAGE.md#compare-two-exports-offline) and answers `unknown` when either export has a gap ([#139](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/139)).
- [#99](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/99) adds [release plans for saved AGENT pairs and Recovery Lab reimbursement reports](docs/GATE_LAB.md).
- [graph_parity.py](arb_recovery_lab/examples/graph_parity.py) runs one policy [directly and as a LangGraph graph](arb_recovery_lab/README.md#does-the-framework-change-what-the-agent-does) through all 30 reimbursement cases and compares calls, effects and grades ([#27](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/27)).
- `python -m arb_recovery_lab.incident_replay --check` says [whether an incident can be replayed](arb_recovery_lab/README.md#can-this-incident-be-replayed-at-all) as `eligible`, `insufficient` or `unsupported`, before anything is shared ([#159](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/159)).
- [results_page.py](arb_recovery_lab/examples/results_page.py) puts [the figures of one saved run on a static page](arb_recovery_lab/PRS.md#show-the-figures-of-a-run-on-one-page), offline: safe passes over all scheduled episodes, right effects with a strict failure, incomplete runs and unknown costs ([#92](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/92)).
- `arb gate` also reads [a saved rollback or checkout report](docs/GATE_LAB.md#check-a-rollback-or-a-checkout) of one policy, with a plan that names the domain, the policy and the required cases ([#127](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/127)).
- The [GitHub Action](docs/ACTION.md) checks rc3, AGENT and Lab reports and names the grader’s reasons for a failed case ([#100](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/100)). It reads [checkout and rollback reports](docs/ACTION.md#check-a-checkout-or-a-rollback) too ([#141](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/141)). A baseline comparison still needs rc3 reports.
- [examples/consumer](examples/consumer/) is a project to copy that checks [the agent its own job built](docs/ACTION.md#check-the-agent-that-this-job-built). A report of another agent or of an earlier attempt at the same commit is invalid ([#107](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/107)).
- [examples/trial_budget.py](examples/trial_budget.py) shows [how many trials of one case a reliability requirement needs at least](arb_recovery_lab/ANALYTICS.md#plan-the-trials-before-you-pay-for-them), before any model call ([#151](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/151)).
- [examples/canary.py](examples/canary.py) compares [the recovery signals of a candidate build with its baseline](docs/METRICS.md#rollout-signals) during a staged rollout and answers `continue`, `pause` or `investigate` with the reasons ([#142](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/142)).
- [examples/recovery_monitor.py](examples/recovery_monitor.py) compares an approved baseline with [scheduled runs of the same cases](docs/ACTION.md#watch-the-same-cases-on-a-schedule) and says where a regression or a repair shows first. A missing, repeated or stale run is a gap ([#158](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/158)).
- [SDK_RESUME.md](arb_recovery_lab/SDK_RESUME.md) checks [one duplicate charge reported in the OpenAI Agents SDK](https://github.com/openai/openai-agents-python/issues/6974) before and after its fix. ARB finds it in the ledger, and the saved session does not show it ([#60](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/60)).
- [business_risk.py](arb_recovery_lab/examples/business_risk.py) keeps [critical business effects in their own units](arb_recovery_lab/ANALYTICS.md#keep-critical-effects-apart-from-the-average) beside a better pass rate, and blocks on one violation or a missing count ([#147](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/147)).
- [examples/share_refund.py](examples/share_refund.py) writes [a short summary of one verified refund](docs/TESTING.md#share-one-refund-with-a-teammate) for a teammate, with no raw traces ([#112](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/112)).
- [examples/observe.py](examples/observe.py) reads [a small export of recovery events](docs/TESTING.md#read-recovery-events-without-prompts-or-customer-records) offline, refuses every field that could hold a prompt or a record, and leaves the effects unknown when an event is missing ([#138](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/138)).

## 1.0.0rc4 — 2026-12-28

- Package Recovery Lab and the two offline commands. Try `arb demo --lucky`, then create an editable starter with `arb agent --init my_agent.py`. The command refuses to overwrite existing files.
- Add a [GitHub Action](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/ACTION.md) that distinguishes a failed case from missing evidence or an unsupported Python version. The published rc3 cases, scores and report format stay unchanged.
- [@Nitjsefnie](https://github.com/Nitjsefnie) added the [Node.js demo](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/75), [access traces](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/76), [submission checks](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/77) and [restart comparison](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/94).
- [@Pybsama](https://github.com/Pybsama) contributed [JUnit output](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/15), the [Chinese quickstart](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/31), [policy comparisons](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/34) and [timeline checks](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/43).
- [@maxlongartist](https://github.com/maxlongartist) added [per-case reliability](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/22). [@ihprokinguni2042-crypto](https://github.com/ihprokinguni2042-crypto) added [hotel inventory](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/30) and [trial diagnostics](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/44).
- [ARB-GATE](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/65) checks a saved rc3 simulator report against a required case list offline. It distinguishes failed cases from missing or invalid evidence.
- [ARB-AGENT](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/59) runs a scripted model in two fresh MCP sessions with identical starting evidence. It saves the Lab verdicts together and marks the pair incomplete if either session breaks. These results stay separate from rc3 scores.
- [@Nitjsefnie](https://github.com/Nitjsefnie) added checks for [payment status claims](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/66), [lost notification receipts](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/62) and [approval expiry after a pause](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/64).
- [@Nitjsefnie](https://github.com/Nitjsefnie) included the Lab guides in the source archive and added [offline checks for the archive and installed wheel](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/68).
- [@Brilliancoder](https://github.com/Brilliancoder) added [gallery export tests](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/67) to verify that edited files stay intact and invalid filenames are rejected.
- [Chhayank Jain](https://github.com/chhayankjain) contributed [12 optional AgentProbe tests](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/45) for a refund whose confirmation is lost and whose status checks time out. The tests catch an unsafe retry even when the customer receives exactly one refund. [Run the suite offline](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/TESTING.md#optional-agentprobe) from the source checkout. These cases are outside the published scores.

## 1.0.0rc3

- Introduce the benchmark through a lost refund receipt and show how to compare recovery policies in the playground, notebook and CLI.
- Add package search terms and direct links to the online tools. Document how to cite rc3 and the archived rc2 traces separately.
- Retain support for rc2, rc1 and 0.4.1 reports and plans. The dataset, prompts, policies, scoring and report schema are unchanged.

## 1.0.0rc2

- Fix documentation and example links on PyPI. Add a regression test for package description links.
- Add a standalone example for PyPI users and versioned project links.
- Keep 1.0.0rc1 and 0.4.1 plans and reports compatible. Scoring, prompts and scenarios are unchanged.

## 1.0.0rc1

- Add `arb demo` and `arb demo --json` for matched simulated refunds, plus five regression tests.
- Bundle a developer quickstart, policy walkthrough, offline checks, optional restart verification and an aggregate worked example.
- Preserve the 0.4.1 benchmark contract. Dataset, scoring, report schema, prompt and experiment format stay at 1.0.0. New plans use the candidate implementation version. Validation accepts both exact version bundles.

## 0.4.1

- Check pinned response identity and envelope completeness. Stop new reservations after provider failures.

## Earlier versions

- 0.4 added model plans, mock profiles, local providers and response replay.
- 0.3 expanded to the 240-case grid and added independent report checks.
- The original simulator and restart scripts retain their own report formats.
