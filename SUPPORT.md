# When an ARB check looks wrong

Stop promotion and keep the original evidence private. Do not disable the required check. The adopting team owns deployment, incident response and internal escalation. Maintainers review reproducible ARB defects as time allows. There is no guaranteed response time, paid support commitment or 24-hour coverage.

| Situation | Where to start |
|---|---|
| Installation or setup question | Check the [pilot guide](examples/CI_PILOT.md). For a public question use [reproducible feedback](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/new?template=reproduction.md) with synthetic inputs only. |
| Reproducible defect, including an unexpected pass | File a [synthetic bug report](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/new?template=reproduction.md) with the smallest failing case. |
| Disputed grade | Follow [result corrections](docs/RESULT_CORRECTIONS.md). Cite the rule and the first disputed observation. |
| Suspected exposure or security issue | Use your organization's private security incident channel. Contain access and involve the security owner. Do not post a public issue, logs or exploit details. |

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
