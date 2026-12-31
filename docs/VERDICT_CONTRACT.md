# ARB gate JSON contract

`arb gate --plan PLAN REPORT` writes one JSON object to standard output and uses the same result to choose its process exit status. This document describes contract version 1 for the source checkout containing [#99](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/99), merged as `b42f7d1`. That source build supports simulator, AGENT-pair, and Lab readers. The published PyPI `1.0.0rc4` wheel supports only the rc3 simulator reader. Both builds print the same `ARB 1.0.0rc4` CLI version, so the version string alone does not identify reader support. The manifest records both distributions and the minimum source revision. The checked-in examples and version pins live in [`examples/verdict-contract/manifest.json`](../examples/verdict-contract/manifest.json); `tests/test_verdict_contract.py` runs the real source CLI against synthetic reports and checks those examples.

## Identify a build before running the gate

Run `arb capabilities --json` on a build containing this command. Save its output alongside the plan. The published rc4 package predates this command. If a required reader is absent or the command fails, stop the job and check the installed build.

| Report | Source CLI | [Source Action](ACTION.md) | Published rc4 gate |
|---|---|---|---|
| rc3 simulator | Yes | Yes | Yes |
| Retained AGENT pair | Yes | Yes | No |
| Lab reimbursement | Yes | Yes | No |
| Checkout and rollback | Yes | Yes | No |

The command describes the local CLI. Pin the Action revision separately. The agent runner can exercise more suites than the gate can read. For example, a restart report cannot substitute for a retained pair.

The `arb-capabilities/1` record names the distribution, version, origin, gate contract and reader schemas. A source checkout reports its Git HEAD when available. An installed package or extracted archive reports a null revision. The `code_sha256` field fingerprints Python sources in both packages, excluding tests and symlinks. Local edits can change that digest at the same revision. Retain the wheel hash separately for artifact verification.

Run `python scripts/check_dist.py` from a clean checkout to compare capabilities and replay the same synthetic reports in the checkout, a clean wheel install and a separate install built from the source archive.

## Exit status and verdict

| Exit status | `verdict` | Meaning | Release decision |
|---:|---|---|---|
| `0` | `pass` | Every required case was present and its evidence verified. | May continue. |
| `1` | `fail` | The required evidence was present and verified, but at least one required case failed. | Block. |
| `2` | `invalid` | The plan or report was missing, incomplete, malformed, incompatible or could not be verified. | Block. Do not treat as a verified failure. |

The process status and JSON verdict are a pair. A consumer must reject an empty response, invalid JSON, an unknown verdict, or a status that does not match the verdict. A zero exit status by itself is not a pass; a nonzero status by itself is not proof of a verified failure.

## Reader-specific fields

- **Simulator reports:** verified results include `policy`, `required`, `missing` and `failed`. A valid report that omits a case from the team's plan is still a verified report, so its policy may be shown with `verdict: invalid` and a non-empty `missing` list. If report evidence itself is damaged, the result is `invalid` and no policy is included.
- **AGENT pairs and Lab reports:** verified results include `required`, `missing` and `failed`. Invalid results contain a generic reason only. Do not infer or display an agent, policy, build ID, or other label from an unverified pair or Lab report.

The CLI intentionally avoids echoing report contents, raw tool arguments, exception text, or unverified names in invalid results.

## Examples

The manifest's `cli_build` describes the source checkout tested here; its `published_release` describes the older PyPI wheel. Do not infer AGENT or Lab support from the shared `1.0.0rc4` version string. The manifest includes real source-CLI output and its expected exit status for each reader:

| Reader | Pass | Verified failure | Invalid |
|---|---|---|---|
| Simulator | Complete reference report | Required blind-retry case fails | Missing required case or damaged evidence |
| AGENT | Complete safe pair | Verified blind-retry episode fails | Incomplete pair or damaged action evidence |
| Lab | Complete two-trial safe report | Verified blind-retry case fails | Missing trial or damaged effects |

All fixtures use synthetic refund data. The plans are written independently of the reports, and the gate is run in a separate process.

## Consumer rule

Parse the complete JSON object and check both values before making a release decision:

1. Accept only the exact statuses documented above.
2. Require `exit 0` with `verdict: pass` to continue.
3. Treat `exit 1` with `verdict: fail` as a verified failure.
4. Treat `exit 2` with `verdict: invalid` as an unusable run, never as a pass or a verified failure.
5. Reject empty output, malformed JSON, unknown verdicts, or any status/verdict mismatch.

The contract is additive only when the version is intentionally updated. Consumers should pin the CLI/report versions recorded in the fixture manifest and review a contract change before upgrading.

## Publish a local verdict badge

`arb badge` reads the team's independent plan and the original report through
the same verifier as `arb gate`. It writes a self-contained SVG to standard
output or to a new file with `--out`. It returns the gate status, including
exit 1 for a verified failure and exit 2 for invalid evidence. Missing files,
damaged reports and a JSON object that merely says `pass` produce an invalid
badge. Missing command arguments are rejected before rendering.

For example, review a synthetic refund run from a checkout of the revision
under review. Use fresh output paths for each review.

```sh
arb plan --seed 42 --workflow refund --suite combined --out plan.json
arb run --seed 42 --workflow refund --suite combined --policy reference --out report.json
arb badge --plan plan.json report.json --revision "$(git rev-parse HEAD)" \
  --evidence report.json --out verdict.svg
```

Keep the plan, report and badge together at an immutable revision. In the
review notes, embed `verdict.svg` with the actual verdict as alt text, such
as `ARB pass` for this example. Wrap the image in a link to `report.json`.
Link to `plan.json` beside it and record the full commit ID under review.

`--revision` and `--evidence` are optional publisher-supplied notes in the
SVG description. The CLI escapes them as text and never follows the link or
verifies that the revision produced the report. With the same verdict and
notes the UTF-8 bytes are identical. The badge contains a visible label and
a distinct symbol for each state. It needs no external assets or services.

The Python renderer `recovery_bench.badge.render_badge` also supports
`inconclusive` for callers with an independently verified inconclusive result.
Only set `verified=True` after verification. Unknown and unverified inputs
render as `invalid`. Gate contract v1 has no inconclusive status, so
`arb badge` never infers it from missing evidence. Keep using the gate's JSON
and exit status for release decisions.

## Verify locally

From the repository root, run:

```sh
python -m unittest tests.test_verdict_contract tests.test_badge
```
