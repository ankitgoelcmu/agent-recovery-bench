# Evaluating ARB for your team

[Troubleshoot a gate or install offline](../SUPPORT.md)

Start with a release decision your team owns. For example, can a worker resume a reimbursement after a timeout without paying twice? Use a synthetic service, a known unsafe change and its repair. Keep the same required cases for both builds.

[Capabilities](#capabilities) · [Data flow and trust](#data-flow-and-trust) · [Pilot checklist](#pilot-checklist) · [Release decisions](#release-decisions)

## Capabilities

**PyPI rc4** refers to the published 1.0.0rc4 distribution. **rc5** describes the candidate wheel. Verify the installed version with `arb --version` and supported readers with `arb capabilities --json`. **Source** refers to this revision of the repository. **Experimental** tools are available for evaluation with the limits below. **Planned** work has no availability guarantee. Pin the revision or distribution you actually test.

| Need | Availability | How to evaluate it |
|---|---|---|
| Compare retry policies | PyPI rc4, rc5 and source | [Run the simulator](GUIDE.md#choose-a-suite) with 240 cases across eight workflows. The six built-in policies run offline. Optional LangGraph restart tests require extra dependencies. |
| Evaluate your agent | PyPI rc4, rc5 and source | [Create an adapter](../arb_recovery_lab/MCP.md#test-your-own-agent) and run the retained pair. Then run all 30 reimbursement cases to catch races that the pair misses. |
| Test handoffs and changes | PyPI rc4, rc5 and source | [Recovery Lab](../arb_recovery_lab/README.md) covers approvals, competing workers, notifications, six rollbacks and 15 checkouts. These scores are separate from the simulator. |
| Require complete coverage in CI | PyPI rc4 for rc3 simulator reports | Keep a [required-case plan](GUIDE.md#require-specific-cases-before-release) under review outside the candidate run. Missing evidence blocks the check. |
| Gate other evidence formats | rc5 CLI and [GitHub Action](ACTION.md) | Check [retained AGENT pairs, Lab reimbursement, checkout and rollback](GATE_LAB.md). Expiry, claims and second-crash adapter reports have separate checks. |
| Compare agent integrations | Source tests and examples | [Retained-pair contract](../arb_recovery_lab/tests/test_retained_conformance.py) and [SDK resume](../arb_recovery_lab/SDK_RESUME.md) cover specific behaviors. Validate your own framework and version. |
| Review a build offline | Experimental, rc5 and source | Rebuild the [Production Reliability Scorecard](../arb_recovery_lab/PRS.md) from a protected plan, policy and private trials. Verify the receipt with a separately stored SHA-256 digest and expected build ID. |
| Assess business impact | Experimental, rc5 and source | Review observed duplicate payments, unauthorized attempts and writes, excess shipments and overwritten repairs. Missing measurements stay unknown. See [receipt examples](../arb_recovery_lab/PRS.md#review-business-effects-and-repeat-reliability). |
| Evaluate consistency | Experimental, source | [Plan a trial budget](../examples/trial_budget.py), report passing controls and [compare paired builds](../examples/replayed_margin.py). A trusted analyst supplies the paired interval. Scripted repetitions cannot establish statistical reliability. |
| Diagnose failures | Source examples | [Replay synthetic timelines](../arb_recovery_lab/incident_replay.py), [inspect in-memory OpenTelemetry spans](../examples/otel_spans.py) or [export JUnit](GUIDE.md#publish-a-junit-report). No continuous production monitoring is included. |
| Challenge a result | Source documentation | [Report a disputed grade](RESULT_CORRECTIONS.md) with a minimal synthetic reproducer and preserve the original result. |

### Planned extensions

- [Runtime compatibility](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/210), [private incident import](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/211) and [collector export](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/212).
- [Human review effort](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/213), [signed provenance and a threat model](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/214), [offline bundles](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/215) and [policy template identity](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/221).

## Data flow and trust

1. **Before the run**, a reviewer selects cases, policy, expected build and tool versions. Store those inputs in a protected job or repository. Keep candidate code from changing them.
2. **During the run**, the harness supplies an agent-visible view. The adapter proposes a decision. Synthetic services record calls and ledger effects separately. The offline scripted path needs no API credentials. Ordinary adapters execute trusted local Python with the runner's permissions. Custom code may access files, environment variables or the network.
3. **After the run**, retain raw evidence privately. Treat prompts, responses, tool arguments, identifiers and CI logs as sensitive. Restrict artifact access and set deletion and retention rules in your own CI and storage. Review even derived summaries before sharing.
4. **During review**, verify the evidence independently. A digest detects changes relative to a trusted copy. It does not authenticate a publisher. Keep signing credentials and production secrets out of adapter jobs.

Use a disposable least-privilege runner. The [Linux isolation example](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/ISOLATION.md) covers a single stateless decision. It does not sandbox arbitrary workflows. Review external dependencies and optional integrations separately. ARB supplies evidence for review and makes no compliance certification.

## Pilot checklist

- Assign a CI owner and name the workflow, release risk and required cases. Use synthetic data only.
- Record the installation source, version, artifact hash or commit and the first setup obstacle. From a checkout run `python -m recovery_bench capabilities --json` to identify supported gate readers.
- [Test the contract](../tests/test_release_conformance.py) with `python -I -m arb_recovery_lab.conformance` from an rc5 install or `python -m unittest tests.test_release_conformance` from a checkout. Passing this test confirms expected behavior on known inputs. Your agent still needs its own evaluation.
- Run the [block and repair walkthrough](../arb_recovery_lab/PRS.md#try-a-block-and-a-repair). Require a fresh, complete report for the current build. Keep the failed run so another reviewer can reproduce it.
- For a [team pilot](../examples/CI_PILOT.md), use one pinned release for both builds. Measure elapsed time from clean installation to the first verified gate result. The target is under 30 minutes. Record whether CI blocked the unsafe change and accepted the repair under the same plan. Repeat on a later revision. Share only an anonymous summary with permission.

## Release decisions

The experimental v2 receipt verifier and the report gate have different exit contracts. For the [receipt verifier](../arb_recovery_lab/PRS.md#verify-the-same-decision-in-another-job), use the following table.

| Evaluation | Exit | Action |
|---|---:|---|
| Pass | 0 | Allow this check for the verified build and policy. |
| Fail | 1 | Block and inspect the failed cases or critical effects. |
| Invalid | 2 | Block and investigate missing, altered or incompatible evidence. |
| Inconclusive | 3 | Hold the build until the evidence meets the predeclared requirements. |

For `arb gate`, follow the [gate verdict contract](VERDICT_CONTRACT.md). Only exit 0 clears the check. A favorable comparison cannot override a failed required case. An approved build still needs production controls and monitoring. [Read the benchmark limitations](LIMITATIONS.md).
