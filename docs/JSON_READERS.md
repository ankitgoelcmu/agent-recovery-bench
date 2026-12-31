# Choosing a JSON reader

Run `arb capabilities --json` on the executable that will run the job. The
[capabilities command](../recovery_bench/cli.py) emits `arb-capabilities/1`.
Check `readers` and `gate_contract` before selecting a plan. Record the build
origin and code digest with the job. A source checkout and a wheel can both
report `1.0.0rc5`. The [offline rc5 example](../examples/offline_rc5.py) and
[rc5 walkthrough](GATE_LAB.md) exercise the released CLI. The wheel also
includes experimental review modules. Use a matching source checkout to run
the example scripts and inspect the linked tests.

## Plan and report pairs

Use `arb gate --plan PLAN REPORT`. Each plan requires a nonempty array of
unique case IDs in `required_cases`. Keep the plan independent of the run.
The [dispatcher](../recovery_bench/gate.py) selects the simulator when the
plan omits `schema`. The [other readers](../recovery_bench/gate_lab.py)
require matching plan and report schemas. Unknown schemas, unsupported
versions, extra plan fields and evidence that fails validation exit 2.

| Pair and synthetic example | Plan fields in addition to required_cases | Report checks |
| --- | --- | --- |
| [Simulator](../tests/test_gate_plan.py) | `seed` and `versions`. No top-level schema. | [validate](../recovery_bench/reporting.py) checks `versions`, `seed`, `manifest_sha256`, `engine`, `selection` and `results`. The gate needs one policy, engine `sim`, matching seed and versions, implementation `1.0.0rc3` and report_schema, dataset and scoring `1.0.0`. A changed manifest fails validation. |
| [AGENT](../tests/test_gate_lab.py) | `schema` = `arb-agent/0.1`, `suite` = `retained`, `agent`, `model`, `build_id`, `versions` (arb `1.0.0rc3`, lab `0.1.0`, mcp `2025-11-25`). | Match schema, versions and identity. Replay both `episodes` and verify actions, first decision, grade, completion and verdict, including the overall completion and verdict. Missing or duplicate episodes invalidate the pair. |
| [Lab](../tests/test_gate_lab.py) | `schema` = `arb-lab/0.1`, `suite` (core, stress or all), `policy`, `trials` and `trial_kind`. | `schema`, `manifest` and `rows`. Check the Lab 0.1.0 manifest against the requested grid and replay every trial, including cases outside the required subset. |
| [Workflow](../arb_recovery_lab/tests/test_workflows.py) | `schema` = `arb-workflows/1`, `domain` (checkout or rollback) and one `policy`. | [verify](../arb_recovery_lab/workflows.py) checks `schema`, `domain`, `policies` and `rows` against the full domain. A one-case plan still requires the other rows. |

### Gate output

[Contract 1](VERDICT_CONTRACT.md) has [synthetic outcomes](../examples/verdict-contract/manifest.json)
under `examples`. The enclosing fixture pins `contract`, `contract_version`,
`cli_version` and `versions`. Individual verdicts have no schema field.
Read `verdict` alongside the exit code. Pass (0) and verified failure (1)
include `required`, `missing` and `failed`. The simulator adds `policy`.
Invalid input (2) can return just `verdict` and `reason` or a simulator
summary listing missing cases. Never interpret missing evidence as a pass.

## Experimental review readers in the 1.0.0rc5 wheel

The published wheel installs the five modules below under `arb_recovery_lab`.
Import them directly to read these artifacts. The links to synthetic tests
point to the source tree and show how to exercise the readers.

- **Paired manifest.** [paired_suite.verify](../arb_recovery_lab/paired_suite.py)
  reconstructs the [synthetic roster](../arb_recovery_lab/tests/test_prs.py).
  `version` is `arb-pairs/0.1`. The body carries `lab`, `reports`, `rules`,
  `counts`, `matched` and `cases`. Both the pinned `sha256` and the complete
  rebuilt object must match or verification raises a value error.
- **Repeat plan and scorecard.** [repeat](../arb_recovery_lab/repeat.py)
  accepts `arb-repeats/0.1` with suite, manifest, case, build, adapter,
  adapter_digest, model_digest, prompt, settings, repeats, seeds and timeout.
  [prs.evaluate](../arb_recovery_lab/prs.py) replays the scheduled trials and
  emits `arb-prs/0.1`. The [synthetic tests](../arb_recovery_lab/tests/test_prs.py)
  exercise plan and scope digests, runner, grader, requirements, counts,
  scheduled trials, per-case metrics, failures, errors, evaluation and decision.
  A mismatched plan cannot establish a passing score. Preserve null or absent
  measurements separately from measured zero.
- **Review receipt.** [release_review](../arb_recovery_lab/release_review.py)
  binds a scorecard to a trusted build, plan, evidence and policy.
  `arb-review-policy/1` requires suite, case, mode, minimum and k.
  `arb-prs-review/1` records scorecard_schema, scorecard_sha256, build_sha256,
  policy_sha256, evidence_sha256 and the [review fields](../arb_recovery_lab/PRS.md).
  [Integrated review](../arb_recovery_lab/decision.py) pairs policy /2 with
  `arb-prs-review/2`. [Receipt tests](../arb_recovery_lab/tests/test_release_review.py)
  show how a changed pin or mismatched evidence invalidates verification.

## Examples that require a source checkout

The wheel omits both scripts below. Run them from the matching repository
revision and see the linked tests under `tests/` for sample inputs.

- **Policy example.** [scorecard_policy.decide](../examples/scorecard_policy.py)
  consumes a separate [synthetic fixture](../tests/test_scorecard_policy.py).
  Pair `arb-example-policy/1` with `verified-fixture/1` carrying build, plan,
  unit and rows. It checks the expected build and plan independently.
  An unsupported schema yields an invalid decision. Insufficient trials can
  put the decision on hold. The result has no schema tag and includes
  policy_sha256, verdict, reasons, cost_usd_cents and decision. Unknown cost
  stays null even if the other cases cost zero.
- **Release manifest.** [release_manifest.review](../examples/release_manifest.py)
  takes a simulator plan and a private report. The [synthetic job](../tests/test_release_manifest.py)
  supplies revision, run, attempt and policy. `arb-demo-manifest/1` contains
  job_sha256, policy, plan_sha256, versions, report_sha256, verdict and failed.
  Review compares canonical bytes and the separately supplied pin. A changed
  input or schema-bearing plan fails verification.
