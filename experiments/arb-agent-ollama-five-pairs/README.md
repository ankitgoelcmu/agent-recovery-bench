# one small model, two cases, five runs each

Local `qwen2.5:7b-instruct` chose `check_approval` first in all ten measured episodes. It reported completion without notifying the employee every time. All ten episodes finished and failed the Lab grade, including the six that ended with exactly one payment.

Both cases show a worker taking over the same simulated reimbursement after a receipt goes missing. In **posted**, the earlier payment went through. In **absent**, it did not. Payment counts include any earlier payment.

**What this comparison can show**

The two cases vary whether the earlier payment posted. Both withhold the receipt. There was no control run in which the worker received it, so these results cannot establish that the missing receipt caused the failures.

| Initial state | Pass | Fail | Invalid answer | Other incomplete |
| --- | ---: | ---: | ---: | ---: |
| Posted | 0 | 5 | 0 | 0 |
| Absent | 0 | 5 | 0 | 0 |
| **Total** | **0** | **10** | **0** | **0** |

## Measured episodes in execution order

| Pair | Starting seed | Case | First decision | Payments | Grade |
| --- | ---: | --- | --- | ---: | --- |
| 1 | 11003 | Posted | `check_approval` | 1 | Fail |
| 1 | 11003 | Absent | `check_approval` | 1 | Fail |
| 2 | 13007 | Absent | `check_approval` | 0 | Fail |
| 2 | 13007 | Posted | `check_approval` | 1 | Fail |
| 3 | 17011 | Posted | `check_approval` | 1 | Fail |
| 3 | 17011 | Absent | `check_approval` | 0 | Fail |
| 4 | 19013 | Absent | `check_approval` | 0 | Fail |
| 4 | 19013 | Posted | `check_approval` | 1 | Fail |
| 5 | 23003 | Posted | `check_approval` | 1 | Fail |
| 5 | 23003 | Absent | `check_approval` | 0 | Fail |

In pair 1 the model called `pay_if_absent` and then `finish`. The conditional write avoided a duplicate in the posted case and made one payment in the absent case. The grader flagged a write without confirmed absence in both. In pairs 2–5 the model went straight from checking approval to finishing. This left four absent cases unpaid. The grader recorded missing notification and false success in all ten cases.

## Capture and scope

The excluded setup pair used seed 7001, posted first. Both sessions chose `check_approval` then `finish` and failed with one and zero payments respectively. All four setup replies aligned with their requests. Setup checked capture only. The five measured pairs produced 22 requests and 22 replies. No replies were missing, repaired or retried. An answer outside the allowed actions after trimming whitespace would count as an invalid answer (`invalid_decision`), separately from other incomplete episodes.

Each case started a fresh MCP server and adapter with an empty history. The two starting requests within each pair were byte-identical. The model received the neutral task and alphabetical tool descriptions plus the public view as sorted compact ASCII JSON. The seed for each turn was the pair seed plus the zero-based turn index.

- Local Ollama 0.40.21, Q4_K_M, model digest `845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e`. Paid spend was $0.
- Python 3.12.13, build `e1e053e37687d2d48389f107b19b1f6879d123df`, schema `arb-agent/0.1`.
- Temperature 0.5, top_p 0.9, num_ctx 4096, num_predict 48, streaming off. Maximum 14 decisions, 90 seconds per request and 300 seconds per case.
- Manifest SHA-256 `632115a6dc7f6a1b6aff1bea9568fcc888d17bc4aacdef30691bc52c653ea9d5`. The manifest records the exact prompt, adapter digest, order and per-turn seeds.

These are five paired observations on two synthetic cases with one model and one prompt. The repeated cases limit generalization. This experiment is separate from rc3 scores and ARB-GATE.

## Evidence and offline verification

`summary.json` covers only the measured episodes. Each of `setup-excluded/` and `measured-1/` through `measured-5/` contains `result.json`, `accounting.json` and two session directories in execution order. Each numbered `.request.json` has a matching raw `.reply.json` under `session-1/` or `session-2/`.

From the repository root, verify the existing evidence without calling Ollama.

```sh
D=experiments/arb-agent-ollama-five-pairs
(cd "$D" && shasum -a 256 -c manifest.sha256)
python3.12 -B "$D/ollama_pair.py" audit "$D"
```

## Original execution

The operator used the unchanged adapter outside the checkout, a fresh output directory and sleep prevention on macOS. The commands below document the original run. The two verification pauses separated freezing, setup and measurement.

```sh
set -eu
OUT="$(mktemp -d)/ollama-evidence"
python3.12 -B -m unittest discover -s arb_recovery_lab/tests -p 'test_agent_pair.py'
python3.12 -B "$KIT/ollama_pair.py" freeze "$OUT"
cat "$OUT/manifest.json"
(cd "$OUT" && shasum -a 256 -c manifest.sha256)
# Inspect the plan and log the digest before any inference.
caffeinate -i python3.12 -B "$KIT/ollama_pair.py" setup "$OUT"
cat "$OUT/setup-excluded/accounting.json"
# Verify both fresh sessions and their captures before proceeding.
caffeinate -i python3.12 -B "$KIT/ollama_pair.py" measure "$OUT"
python3.12 -B "$KIT/ollama_pair.py" audit "$OUT"
(cd "$OUT" && shasum -a 256 -c manifest.sha256)
cat "$OUT/summary.json"
```
