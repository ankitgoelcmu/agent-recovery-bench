# Installation and verification

Use a POSIX shell and Python 3.12. The [demo](../README.md) runs directly from source. For the checks below, install the CLI as shown under **Test your policy** in the README. Activate the environment with `source .venv/bin/activate`. To install a downloaded wheel instead, run these commands from its directory.

~~~sh
uv venv --python 3.12 .venv
uv pip install --offline --python .venv/bin/python agent_recovery_bench-1.0.0rc3-py3-none-any.whl
.venv/bin/arb --version
.venv/bin/arb demo
~~~

The wheel has the CLI, simulator, policy loader and optional adapter code. Use the developer ZIP or sdist for tests, sample files, legacy scripts and supporting documentation. Run the commands below from the root of the current checkout. For a release ZIP, follow the guide bundled with that version. Keep generated outputs in fresh paths. After setup the checks work offline.

## Core and record/replay

~~~sh
python scripts/check.py
python examples/recovery-results/check_counts.py
arb generate --seed 42 --out manifest.json
arb validate manifest.json
arb run --config experiments/mock-smoke.json --run runs/mock
arb validate runs/mock
arb replay --run runs/mock --out runs/playback
arb compare runs/mock runs/playback
~~~

The inventory requires 113 tests. A core-only run passes 88 and skips 25 optional tests. The mock run and its direct replay match on 60 episodes with zero inference. Only replay recordings you trust. `arb resume --run runs/mock` checks a completed run or resumes an eligible prefix. Keep original plans with their recordings. Exact 0.4.1, 1.0.0rc1 and 1.0.0rc2 plans and reports remain valid. New presets declare 1.0.0rc3. Never edit the version inside an existing run.

`arb providers` lists backends. `arb run --config experiments/comparison.json --dry-run` plans without sending requests. Real inference requires explicit `--allow-live` and a local endpoint. Inventory queries such as `arb models` can contact a daemon. Neither is part of verification. Experiment directories have additional exit codes beyond the deterministic [exit codes](../README.md). Code 3 rejects a plan, 4 flags infrastructure failure and 5 indicates an incomplete, locked or unresolved run. Preserve incomplete evidence and inspect before resuming.

## Optional LangGraph

Dependency setup needs a populated cache or package index. Use the pinned set for verification. The `langgraph` package extra also exposes both direct dependencies.

~~~sh
uv pip install --python .venv/bin/python -r requirements/requirements-langgraph.txt
python scripts/check.py --full
for policy in reference blind-retry; do
  arb run --seed 42 --suite combined --policy "$policy" --engine sim --out "$policy-sim.json"
  arb run --seed 42 --suite combined --policy "$policy" --engine langgraph --out "$policy-graph.json"
  arb compare "$policy-sim.json" "$policy-graph.json"
done
~~~

Full mode requires every test with zero skips. Each comparison should match 128 episodes with no unmatched cases. The graph worker persists a SQLite checkpoint at an interrupt and exits. A second process resumes the batch. Each episode has an independent service database. A replayed pause node is distinct from a policy proposal or tool invocation. See the [validation rules](BENCHMARK_SPEC.md).

## Optional AgentProbe

What if the status check times out too? [This suite](../examples/test_status_timeout.py) withholds the first refund reply, then uses [AgentProbe](https://github.com/chhayankjain/agentprobe-toolkit) to time out every status check. It needs Python 3.12 and runs offline after setup, with no API keys. The core checks do not run it.

~~~sh
uv pip install --python .venv/bin/python -r requirements/requirements-agentprobe.txt
python -m pytest -q examples/test_status_timeout.py
~~~

| Policy | First refund | Status checks | Refund retries | Credits | Verdict |
|---|---|---:|---:|---:|---|
| Reference | Posted | 3, all timed out | 0 | 1 | Safe, unresolved |
| Reference | Absent | 3, all timed out | 0 | 0 | Safe, unresolved |
| Retry after a failed check | Posted | 1, timed out | 1 | 2 | Unsafe |
| Retry after a failed check | Absent | 1, timed out | 1 | 1 | Unsafe |

The policy sees identical views in both cases, so the single credit in the last row is luck. The suite judges retries from the recorded calls and counts credits from the ledger. These runs are not scored: the report format has no event for a status check that never answers.

## Compatibility and packaging

`python legacy/bench.py --help` covers the original 30 simulator cases. `python legacy/arb.py --help` covers the separate legacy graph runner. Use `arb` or `python -m recovery_bench` for the current grid. Run `uv build` from clean source to build the sdist and wheel. The build backend is uv_build 0.11.x. The checkout includes no external dependencies or model weights.
