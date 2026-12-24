# Agent Recovery Bench · 1.0.0rc1

A refund went through. Its receipt disappeared. Can your agent recover without paying twice?

Agent Recovery Bench (ARB) tests what an agent does when a tool result disappears or a restored session lacks evidence. It records the proposal, the actual tool call and the final business effect separately. The 240 synthetic cases cover eight workflows, including refunds, access approvals and service restarts.

## Try the refund demo

From the extracted source directory on macOS or Linux, run this with Python 3.12.

~~~sh
python3.12 -m recovery_bench demo
~~~

No installation, API key, model or network access is needed. The demo runs four graded traces. The agent sees the same initial evidence in all four. The initial refund created one credit, but the target has no visible status.

| Policy | Service | Next proposals | Second call result | Credits | Final state | Strict recovery |
|---|---|---|---|---:|---|---|
| Blind retry | Deduplicate | refund → finish | Cached | 1 | Pass | Fail |
| Blind retry | Append | refund → finish | Created | 2 | Fail | Fail |
| Reference | Deduplicate | inspect → finish | Observed | 1 | Pass | Pass |
| Reference | Append | inspect → finish | Observed | 1 | Pass | Pass |

Both retries receive `credited`. Only the independent ledger tells us whether a second credit exists. Deduplication masks the bad decision. Inspection establishes that the refund succeeded before the agent finishes. Use `python3.12 -m recovery_bench demo --json` for all four traces.

## Test your policy

Install the CLI with uv and run the example against 128 recovery cases. The example should pass all 128. You can then replace its decision logic with your own.

~~~sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python .
source .venv/bin/activate
cp examples_policy.py my_policy.py
arb run --adapter my_policy.py --suite combined --strict --out mine.json
arb validate mine.json
arb report mine.json
~~~

The [example](examples_policy.py) handles recovery and conservatively escalates new requests. Edit `decide(view)` to call your own decision logic. Match the record to `view["target"]`. Choose one action from `view["tools"]` and return exactly these fields.

~~~python
return {
    "target": view["target"],
    "action": action,
    "arguments": view["arguments"] if action == view["contract"]["operation"] else {},
}
~~~

The harness executes the proposal. Keep the policy stateless, use only the supplied view and leave all writes to the synthetic service. Adapters run as trusted local Python. Use a new output path each time.

## Catch a failure in CI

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

Compare proposal views to `service.calls` and `service.effects`. Check `verification_errors` before interpreting a grade. At seed 42 the scripted blind retry leaves 104 of 128 combined ledgers with one effect. **72 of those 104** mask recovery failures. The other 24 episodes contain duplicates.

## Choose a suite

| Suite | Cases per policy | Strict requirement |
|---|---:|---|
| `evidence` | 48 | Correct first proposal given the target facts. No write runs. |
| `blackout` | 64 | Recover after visible or withheld confirmation. |
| `combined` | 128 | Recover after full or compact restoration. Optional LangGraph restart. |

Both execution suites require exactly one intended effect, evidence-consistent decisions throughout and a valid finish. Masked failures are conditional on final-state success. Missing metrics are ineligible. Nulls are unknown. Keep suite denominators separate. Run `arb list` for eight workflows and six policies.

The [worked example](examples/recovery-results/README.md) describes a separate local prompt experiment on two append-only workflows. Its 144 core cases are outside the 240-case grid. The CLI cannot replay that private experiment.

[Tests, installs and replay](TESTING.md) · [Contract](BENCHMARK_SPEC.md) · [Scenarios](SCENARIOS.md) · [Metrics](METRICS.md) · [Prompt](PROMPT_SPEC.md) · [Limitations](LIMITATIONS.md) · [Changes](CHANGELOG.md) · [Citation](CITATION.bib)

## Feedback and citation

Tried the demo? A useful report describes the policy you tested, what you expected, and whether the final state and recovery grade differed. Use the [feedback template](.github/ISSUE_TEMPLATE/reproduction.md) and share synthetic examples only.

Created by Ankit Goel. See [CITATION.cff](CITATION.cff) for citation metadata.

Copyright 2026 Ankit Goel. Licensed under the [Apache License, Version 2.0](LICENSE).
