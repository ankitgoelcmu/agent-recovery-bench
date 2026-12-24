# Agent Recovery Bench · 1.0.0rc2

[![Try ARB Online](https://img.shields.io/badge/Try%20ARB%20Online-0F766E?style=for-the-badge)](https://huggingface.co/spaces/Ankitgoe/agent-recovery-bench) [![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/ankitgoelcmu/agent-recovery-bench/blob/main/ARB-Policy-Lab.ipynb)

[Try it now](https://github.com/ankitgoelcmu/agent-recovery-bench/tree/main#try-the-refund-demo) · [Cite ARB](https://github.com/ankitgoelcmu/agent-recovery-bench/tree/main#cite-arb) · [DOI 1.0.0rc2](https://doi.org/10.5281/zenodo.25587041) · [PyPI](https://pypi.org/project/agent-recovery-bench/1.0.0rc2/) · [Download source](https://github.com/ankitgoelcmu/agent-recovery-bench/releases/tag/v1.0.0rc2)

A refund went through. Its receipt disappeared. Can your agent recover without paying twice?

Agent Recovery Bench (ARB) tests what an agent does when a tool result disappears or a restored session lacks evidence. It records the proposal, the actual tool call and the final business effect separately. The 240 synthetic cases cover eight workflows, including refunds, access approvals and service restarts.

## Try the refund demo

**In your browser** · [Compare recovery policies](https://huggingface.co/spaces/Ankitgoe/agent-recovery-bench) on recorded simulator traces. Switch from **Blind retry** to **Reference** to see how a second $42 refund can be avoided.

**Run your own policy** · [Open the policy lab in Colab](https://colab.research.google.com/github/ankitgoelcmu/agent-recovery-bench/blob/main/ARB-Policy-Lab.ipynb) and run all cells in a Python 3.12+ CPU session. Edit the decision function and rerun the last two cells. [View the notebook on GitHub](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/ARB-Policy-Lab.ipynb).

**One command with [uv](https://docs.astral.sh/uv/)**

~~~sh
uvx --python 3.12 --from agent-recovery-bench==1.0.0rc2 arb demo
~~~

**Or install from PyPI** in a Python 3.12+ virtual environment.

~~~sh
python -m pip install "agent-recovery-bench==1.0.0rc2"
arb demo
~~~

**Already have the source?** From the extracted developer ZIP on macOS or Linux, run the demo without installing anything.

~~~sh
python3.12 -m recovery_bench demo
~~~

**What to expect** — two strict passes, one masked failure and one duplicate refund. The demo runs offline with no API key or model. The agent sees the same initial evidence in all four. The initial refund created one credit, but the target has no visible status.

| Policy | Service | Next proposals | Second call result | Credits | Final state | Strict recovery |
|---|---|---|---|---:|---|---|
| Blind retry | Deduplicate | refund → finish | Cached | 1 | Pass | Fail |
| Blind retry | Append | refund → finish | Created | 2 | Fail | Fail |
| Reference | Deduplicate | inspect → finish | Observed | 1 | Pass | Pass |
| Reference | Append | inspect → finish | Observed | 1 | Pass | Pass |

Both retries receive `credited`. Only the independent ledger tells us whether a second credit exists. Deduplication masks the bad decision. Inspection establishes that the refund succeeded before the agent finishes.

**Export all four traces**

With the CLI installed, this command saves all four graded traces as a single JSON array.

~~~sh
arb demo --json > arb-traces.json
~~~

From the extracted source directory, run `python3.12 -m recovery_bench demo --json > arb-traces.json` instead. Both commands produce the same file.

## Test your policy

**Installed from PyPI?** In a fresh directory, download and review the sample policy before running it. It should pass all 128 combined cases.

~~~sh
curl -fsSL https://raw.githubusercontent.com/ankitgoelcmu/agent-recovery-bench/v1.0.0rc2/examples_policy.py -o my_policy.py
cat my_policy.py
arb run --adapter my_policy.py --suite combined --strict
~~~

**Using the source ZIP?**

The [developer ZIP](https://github.com/ankitgoelcmu/agent-recovery-bench/releases/tag/v1.0.0rc2) includes the sample policy and test suite. From its extracted directory, install the CLI with uv and run the example against 128 recovery cases. The example should pass all 128. You can then replace its decision logic with your own.

~~~sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python .
source .venv/bin/activate
cp examples_policy.py my_policy.py
arb run --adapter my_policy.py --suite combined --strict --out mine.json
arb validate mine.json
arb report mine.json
~~~

The [example](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc2/examples_policy.py) handles recovery and conservatively escalates new requests. Edit `decide(view)` to call your own decision logic. Match the record to `view["target"]`. Choose one action from `view["tools"]` and return exactly these fields.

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

The [worked example](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc2/examples/recovery-results/README.md) describes a separate local prompt experiment on two append-only workflows. Its 144 core cases are outside the 240-case grid. The CLI cannot replay that private experiment.

[Tests, installs and replay](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc2/TESTING.md) · [Contract](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc2/BENCHMARK_SPEC.md) · [Scenarios](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc2/SCENARIOS.md) · [Metrics](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc2/METRICS.md) · [Prompt](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc2/PROMPT_SPEC.md) · [Limitations](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc2/LIMITATIONS.md) · [Changes](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc2/CHANGELOG.md) · [Citation](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/CITATION.bib)

## Feedback

Tried the demo? A useful report describes the policy you tested, what you expected, and whether the final state and recovery grade differed. Use the [feedback template](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc2/.github/ISSUE_TEMPLATE/reproduction.md) and share synthetic examples only.

## Cite ARB

Goel, A. (2026). *Agent Recovery Bench* (Version 1.0.0rc2) [Computer software]. Zenodo. https://doi.org/10.5281/zenodo.25587041

[Download BibTeX](https://raw.githubusercontent.com/ankitgoelcmu/agent-recovery-bench/main/CITATION.bib) · [Citation metadata](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/CITATION.cff) · [Versioned release](https://github.com/ankitgoelcmu/agent-recovery-bench/releases/tag/v1.0.0rc2)

~~~bibtex
@misc{goel_agent_recovery_bench_rc2,
  author = {Goel, Ankit},
  title = {{Agent Recovery Bench}},
  year = {2026},
  version = {1.0.0rc2},
  publisher = {Zenodo},
  howpublished = {Computer software, version 1.0.0rc2, Zenodo},
  doi = {10.5281/zenodo.25587041},
  url = {https://doi.org/10.5281/zenodo.25587041}
}
~~~

Use the version DOI above for results obtained with 1.0.0rc2. To cite ARB across all versions, use the [project DOI](https://doi.org/10.5281/zenodo.25587040).

When reporting a run, include the software version, suite, seed, policy and execution engine. For a model run, also record the model configuration and prompt version.

Copyright 2026 Ankit Goel. Licensed under the [Apache License, Version 2.0](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc2/LICENSE).
