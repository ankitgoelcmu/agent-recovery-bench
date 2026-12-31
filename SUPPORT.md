# When an ARB check looks wrong

Stop promotion and keep the original evidence private. Do not disable the required check. The adopting team owns deployment, incident response and internal escalation. Maintainers review reproducible ARB defects as time allows. There is no guaranteed response time, paid support commitment or 24-hour coverage.

| Situation | Where to start |
|---|---|
| Installation or setup question | [Check the setup](#check-the-setup-before-the-first-run) and the [pilot guide](examples/CI_PILOT.md). For a public question use [reproducible feedback](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/new?template=reproduction.md) with synthetic inputs only. |
| Reproducible defect, including an unexpected pass | File a [synthetic bug report](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/new?template=reproduction.md) with the smallest failing case. |
| Disputed grade | Follow [result corrections](docs/RESULT_CORRECTIONS.md). Cite the rule and the first disputed observation. |
| Suspected exposure or security issue | Use your organization's private security incident channel. Contain access and involve the security owner. Do not post a public issue, logs or exploit details. |

## Check the setup before the first run

```sh
arb doctor --check --output-dir . --adapter my_agent.py
```

This runs offline and contacts no service. It is newer than rc5, so from a checkout use `python -m recovery_bench doctor --check`. Each line has a check ID and a status. A problem comes with one fix. The output holds no paths or environment values.

| Check | What it needs | Fix |
|---|---|---|
| `python` | Python 3.12 or later | Create the environment with a supported Python. |
| `package` | The metadata, and each file in [`recovery_bench/files.txt`](recovery_bench/files.txt) as pip recorded it. A checkout has no such record and passes. | Reinstall the approved wheel in a new virtual environment. |
| `langgraph` | Nothing. The integration is optional, and `absent` is no problem. `advisory` means that only one of its two packages is there, or another version than ARB pins. | `python -m pip install "agent-recovery-bench[langgraph]"` |
| `conformance` | The [synthetic release contract](docs/TESTING.md) passes. It can take a minute. | Run `python -I -m arb_recovery_lab.conformance` to see the failure, then reinstall. In a checkout leave out `-I`. |
| `output` | A file can be written to the folder and read back. The file is removed again. | Name an existing folder that you can write to with `--output-dir DIR`. |
| `adapter` | With `--adapter FILE`, a `.py` file without syntax errors that defines `decide`. Its code does not run. | Correct the file. If it gets `decide` in another way, add `--import-adapter`. |

`--import-adapter` runs the top level of the file in a separate `python -I` process and stops it after ten seconds. That process is no sandbox. Use it only for code you trust.

By default, `arb doctor --check` prints advisories and exits 0 so CI can continue. Use `arb doctor --check --strict` to fail a job on advisories. Both modes print the same findings.

| Setup | Default exit | Strict exit |
|---|---|---|
| Healthy, including absent optional packages | 0 | 0 |
| Advisories only | 0 | 1 |
| Any broken check, even alongside advice | 2 | 2 |

These are diagnostics. They say nothing about whether a build or an adapter is safe to release. Only `arb gate` with a reviewed plan does.

## Recheck the decision

1. Preserve the artifact, original report, reviewed plan, build identity and job output in restricted storage under your retention policy. Record the wheel hash separately. A checksum does not authenticate a producer.
2. In a clean environment reinstall the same approved wheel. Keep the reviewed plan fixed. Use fresh output paths and rerun the producer and gate. Check both exit codes. A verified failure (1) differs from invalid evidence (2). Any nonzero exit or missing result blocks promotion.
3. Test a proposed fix against the original synthetic reproducer and a known good control. Require the expected block and the passing control. Record the fixed revision and outcomes on the report. Confirm the required CI rule still enforces the decision.

## Two rc5 examples

Run the [retained pair](README.md#require-specific-cases-before-release) or the offline check below.

- **Missing report.** Before the producer runs, the gate returns 2. Check the job dependency and file path with the CI owner. On rc5 the unchanged plan passes after the starter produces both cases. If a valid fresh report is still unreadable, file a synthetic bug.
- **Suspected incorrect pass.** A green result for demo-1 gets reused for demo-2. Recheck the original report against the reviewed demo-2 plan. The mismatched build must exit 2. If it does, fix the stale CI input and rerun demo-2. If the mismatch passes, preserve both files privately and report a minimal synthetic reproduction.

## Disconnected installation

Use [the offline helper](examples/offline_rc5.py) from a trusted checkout. Tested on Debian 13 x86-64 with CPython 3.12, SQLite, venv and ensurepip. Obtain the [published rc5 base wheel](https://pypi.org/project/agent-recovery-bench/1.0.0rc5/#files) in a connected staging environment. Review the SHA-256 against your trusted release record. Keep the checker independent of the bundle.

```sh
python3.12 -I examples/offline_rc5.py bundle --prepare-from wheelhouse
# Transfer bundle separately. Deny outbound networking on the test runner.
python3.12 -I examples/offline_rc5.py bundle
```

The first command creates a new directory with one wheel, a hash-pinned requirements file and a CycloneDX 1.5 software bill of materials. It covers the base package only. Python, OS libraries, pip and optional dependencies such as LangGraph are outside the inventory. The second command checks every file before installing in a temporary environment, verifies capabilities and conformance, then runs the two examples. An exit of 0 means all expected outcomes occurred. The helper does not enforce network isolation or establish signer identity.

## Copy into a public issue after sanitizing

```text
Package version and wheel SHA-256
OS, architecture, Python version and install method
Sanitized command and exit code for each step
Expected behavior and relevant rule
Observed behavior
Minimal synthetic input and steps to reproduce
Fix verification and control result, when available
```

Exclude credentials, customer data, private traces, raw CI logs and internal paths.
