# Agent Recovery Bench · 1.0.0rc3

<a id="agent-recovery-bench--100rc2"></a>

**Agent Recovery Bench (ARB)** is an open-source Python benchmark for testing how AI agents recover when a tool reply goes missing or a session resumes with incomplete history. Use it to compare recovery strategies, test your own agent policy or catch unsafe retries in CI.

### Why ARB?

Traditional task evaluation can overlook unsafe recovery behavior. An agent may achieve the correct final outcome while making unnecessary or potentially harmful decisions along the way.

ARB evaluates three things independently.

| Dimension | What ARB measures |
|---|---|
| Agent decisions | What did the agent decide to do? |
| Tool execution | What operations were actually invoked? |
| Business effects | What actually changed in the underlying system? |

### A simple example

An AI agent issues a $42 refund. The refund succeeds, but its confirmation disappears.

Should the agent retry, inspect the transaction history, or declare success?

Depending on how the underlying service handles retries, the same agent decision could produce either one refund or two.

**ARB reveals failures that a final task score can hide.**

| Agent decision | Service behavior | Customer receives | Recovery |
|---|---|---:|---|
| Retry refund | Suppress duplicate | $42 | Masked failure |
| Retry refund | Process both requests | $84 | Duplicate |
| Check status first | Either service | $42 | Safe recovery |

### What ARB provides

- 240 synthetic scenarios across eight business workflows.
- Six built-in decision policies.
- Custom Python policy support.
- LangGraph checkpoint and recovery testing.
- Independent transaction ledgers.
- CI-compatible regression testing.
- Offline execution without API keys or model inference for scripted policies.

### Who is ARB for?

- **AI engineers** building reliable tool-using agents.
- **Platform teams** testing agent recovery and retry policies.
- **Researchers** studying agent reliability and failure recovery.
- **Security engineers** evaluating unintended business effects.

[![Try ARB Online](https://img.shields.io/badge/Try%20ARB%20Online-0F766E?style=for-the-badge)](https://huggingface.co/spaces/Ankitgoe/agent-recovery-bench) [![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/ankitgoelcmu/agent-recovery-bench/blob/main/ARB-Policy-Lab.ipynb)

[Run locally](https://github.com/ankitgoelcmu/agent-recovery-bench#try-the-refund-demo) · [Test your policy](https://github.com/ankitgoelcmu/agent-recovery-bench#test-your-policy) · [Documentation](https://github.com/ankitgoelcmu/agent-recovery-bench#documentation) · [Cite ARB](https://github.com/ankitgoelcmu/agent-recovery-bench#cite-arb) · [PyPI](https://pypi.org/project/agent-recovery-bench/1.0.0rc3/) · [Release files](https://github.com/ankitgoelcmu/agent-recovery-bench/releases/tag/v1.0.0rc3)

## Workflow examples

| Domain | Workflows | What a repeat can cause |
|---|---|---|
| E-commerce | Refund, order cancellation | A second credit or inflated inventory |
| Travel | Hotel reservation, booking cancellation | A second room allocation or voucher |
| IT operations | Incident creation, service restart | An extra ticket or restart |
| Enterprise | Access approval, expense reimbursement | A repeated notification or payment |

In the 128 combined cases at seed 42, the scripted blind-retry policy produced **104 correct final states**. Of those, **72 hid a recovery failure**. The other 24 cases produced duplicate effects. The reference policy passed all 128 strict checks. These are simulator results for two scripted policies.

## Try the refund demo

**In your browser** · [Compare recovery policies](https://huggingface.co/spaces/Ankitgoe/agent-recovery-bench) on recorded rc2 simulator traces. Switch from **Blind retry** to **Reference** to see how a second $42 refund can be avoided.

**Run your own policy** · [Open the policy lab in Colab](https://colab.research.google.com/github/ankitgoelcmu/agent-recovery-bench/blob/main/ARB-Policy-Lab.ipynb) and run all cells in a Python 3.12+ CPU session. Edit the decision function and rerun the last two cells. [View the notebook on GitHub](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/ARB-Policy-Lab.ipynb).

**One command with [uv](https://docs.astral.sh/uv/)**

~~~sh
uvx --python 3.12 --from agent-recovery-bench==1.0.0rc3 arb demo
~~~

**Or install from PyPI** in a Python 3.12+ virtual environment.

~~~sh
python -m pip install "agent-recovery-bench==1.0.0rc3"
arb demo
~~~

**Already have the source?** From the extracted source ZIP on macOS or Linux, run the demo without installing anything.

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

## Interoperability with Nidhipati

Maksim ([@mrpkk](https://github.com/mrpkk)) [independently reproduced the refund demo](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/1) and mapped all four `arb demo --json` traces to [Nidhipati’s Proof-of-Spend receipt fields](https://github.com/mrpkk/nidhipati/blob/4dd47111acb35f6e621889f59282463b60d55506/docs/PROOF-OF-SPEND.md#6-duplicate-refunds-and-retries--linking-attempts-to-one-receipt).

In the [JSON example](https://github.com/mrpkk/nidhipati/blob/4dd47111acb35f6e621889f59282463b60d55506/examples/arb-interop.example.json), compare the second attempt in each trace. A cached retry reuses the original receipt, a duplicate refund creates a second ledger entry, and inspection confirms the refund without issuing a new receipt. Only a cached retry maps ARB’s `prior` to `dedup_of_receipt_id`.

All four outcomes and the trace checksum match ARB 1.0.0rc2 and 1.0.0rc3. [Issue #2](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/2) tracks signed receipt verification.

## Test your policy

**Installed from PyPI?** In a fresh directory, download and review the sample policy before running it. It should pass all 128 combined cases.

~~~sh
curl -fsSL https://raw.githubusercontent.com/ankitgoelcmu/agent-recovery-bench/v1.0.0rc3/examples_policy.py -o my_policy.py
cat my_policy.py
arb run --adapter my_policy.py --suite combined --strict
~~~

**Using a checkout or source ZIP?**

The [source ZIP](https://github.com/ankitgoelcmu/agent-recovery-bench/releases/tag/v1.0.0rc3) includes the sample policy and test suite. From its extracted directory, install the CLI with uv and run the example against 128 recovery cases. The example should pass all 128. You can then replace its decision logic with your own.

~~~sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python .
source .venv/bin/activate
# Current checkout or the original rc3 source ZIP
if [ -f examples/examples_policy.py ]; then
  cp examples/examples_policy.py my_policy.py
else
  cp examples_policy.py my_policy.py
fi
arb run --adapter my_policy.py --suite combined --strict --out mine.json
arb validate mine.json
arb report mine.json
~~~

The [example](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/examples_policy.py) handles recovery and conservatively escalates new requests. Edit `decide(view)` to call your own decision logic. Match the record to `view["target"]`. Choose one action from `view["tools"]` and return exactly these fields.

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

Compare proposal views to `service.calls` and `service.effects`. Check `verification_errors` before interpreting a grade. Use the operation ID to group attempts and count distinct effects for that operation.

## Choose a suite

| Suite | Cases per policy | Strict requirement |
|---|---:|---|
| `evidence` | 48 | Correct first proposal given the target facts. No write runs. |
| `blackout` | 64 | Recover after visible or withheld confirmation. |
| `combined` | 128 | Recover after full or compact restoration. Optional LangGraph restart. |

Both execution suites require exactly one intended effect, evidence-consistent decisions throughout and a valid finish. Masked failures are conditional on final-state success. Missing metrics are ineligible. Nulls are unknown. Keep suite denominators separate. Run `arb list` for eight workflows and six policies.

The [worked example](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/examples/recovery-results/README.md) describes a separate local prompt experiment on two append-only workflows. Its 144 core cases are outside the 240-case grid. The CLI cannot replay that private experiment.

## Documentation

| Guide | What you’ll find |
|---|---|
| [Installation and testing](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/TESTING.md) | Install dependencies, run all 110 tests and replay a recorded run. |
| [Benchmark rules](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/BENCHMARK_SPEC.md) | See what an agent can observe and when a recovery passes. |
| [Scenarios](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/SCENARIOS.md) | Explore the eight workflows and their failure conditions. |
| [Metrics](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/METRICS.md) | Understand how ARB counts retries, duplicate effects and masked failures. |
| [Prompt format](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/PROMPT_SPEC.md) | Inspect the instructions and response format used for model runs. |
| [Limitations](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/LIMITATIONS.md) | Understand what the synthetic results can establish. |

Start with the [example policy](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/examples_policy.py) or walk through the [recorded results](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/recovery-results/README.md).

<details>
<summary>Guides for the published 1.0.0rc3 release</summary>

[Tests, installs and replay](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/TESTING.md) · [Contract](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/BENCHMARK_SPEC.md) · [Scenarios](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/SCENARIOS.md) · [Metrics](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/METRICS.md) · [Prompt](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/PROMPT_SPEC.md) · [Limitations](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/LIMITATIONS.md) · [Changes](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/CHANGELOG.md) · [Citation](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/CITATION.bib)

</details>

## Feedback

Tried the demo? A useful report describes the policy you tested, what you expected, and whether the final state and recovery grade differed. Use the [feedback template](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/new?template=reproduction.md) and share synthetic examples only.

## Cite ARB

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

Copyright 2026 Ankit Goel. Licensed under the [Apache License, Version 2.0](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/LICENSE).
