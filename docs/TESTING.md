# Installation and verification

With Python 3.12+ and SQLite, install the rc5 candidate to run the [refund demo](GUIDE.md#try-the-refund-demo) and [test your own agent](../arb_recovery_lab/MCP.md#test-your-own-agent) from an empty folder. Both run offline after installation. The developer checks below use a POSIX shell and a clean checkout.

To run the commands below as `arb`, install the current checkout in a fresh environment. Building from source needs a cached build backend or access to a package index.

~~~sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python .
. .venv/bin/activate
arb --version
arb demo --lucky
~~~

If you already built the wheel in `dist/`, replace the install line with `uv pip install --offline --python .venv/bin/python dist/agent_recovery_bench-1.0.0rc5-py3-none-any.whl`. The wheel includes the simulator, Recovery Lab, `arb gate` and `arb agent`. Use the checkout for tests, example scripts and guides.

Expect package version **1.0.0rc5** and report implementation **1.0.0rc3**. The simulator keeps the published 240 cases, their scoring and the rc3 report format. The [PyPI rc4 gate](GUIDE.md#require-specific-cases-before-release) reads only single-policy rc3 simulator reports. The current checkout also reads [saved AGENT pairs and Lab reports](GATE_LAB.md). The rc5 wheel adds those readers plus checkout and rollback. Run `arb capabilities --json` and `python -I -m arb_recovery_lab.conformance` outside the checkout to verify the installed contract. To reproduce the original package, use the [rc3 instructions](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v1.0.0rc3/TESTING.md).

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

Use fresh output paths. The core check verifies the [required test inventory](../scripts/required_tests.txt) and allows skips for optional integrations. The mock run and replay should match on 60 episodes without inference. Only replay recordings you trust. `arb resume --run runs/mock` checks a completed run or resumes an eligible prefix. Keep original plans with their recordings. Exact 0.4.1, 1.0.0rc1 and 1.0.0rc2 plans and reports remain valid. Never edit the version inside an existing run.

`arb providers` lists backends. `arb run --config experiments/comparison.json --dry-run` plans without sending requests. Real inference requires explicit `--allow-live` and a local endpoint. Inventory queries such as `arb models` can contact a daemon. Neither is part of verification. Experiment directories have additional exit codes beyond the deterministic [exit codes](GUIDE.md#catch-a-failure-in-ci). Code 3 rejects a plan, 4 flags infrastructure failure and 5 indicates an incomplete, locked or unresolved run. Preserve incomplete evidence and inspect before resuming.

## Optional pytest release check

With pytest installed and the installed `arb` command on PATH, run this from the checkout.

~~~sh
python -m pytest -q examples/pytest_refund.py
~~~

The example fixes one required refund before creating a fresh report per test.
The reference passes. Blind retry fails that refund, while a blackout-only run
omits the required combined case. The tests expect both negative outcomes so
that a green suite shows the gate caught each problem.

For a real release, require exit code 0 and a pass verdict for your own report.
Removing the report blocks the release because the gate cannot verify the
required refund without it.

## Recovery Lab

Run the Lab tests separately from the core checks. These commands use synthetic data and the Python standard library.

~~~sh
python -m unittest discover -s arb_recovery_lab/tests
python -m arb_recovery_lab.community
python -m arb_recovery_lab run --suite all --policy payment-first --policy permission-first --strict
python -m arb_recovery_lab.race --rounds 5
~~~

Both policies should pass all 30 reimbursement cases. The [Lab guide](../arb_recovery_lab/README.md) explains the controls and SQLite race. For the two lost-receipt cases, run the [scripted pair](../arb_recovery_lab/MCP.md#run-a-scripted-agent-pair) and check the payment counts in both result files.

## Node.js reader

~~~sh
node --test examples/node/read-demo.test.mjs
~~~

The [demo reader](GUIDE.md#read-the-demo-in-nodejs) needs Node.js 18 or newer and no packages. One test reads a fresh `python -m recovery_bench demo --json` export and is skipped without Python 3.12.

## Optional LangGraph

Dependency setup needs a populated cache or package index. Use the pinned set for verification. The `langgraph` package extra also exposes both direct dependencies.

~~~sh
uv pip install --python .venv/bin/python -r requirements/requirements-langgraph.txt -r requirements/requirements-opentelemetry.txt
python scripts/check.py --full
for policy in reference blind-retry; do
  arb run --seed 42 --suite combined --policy "$policy" --engine sim --out "$policy-sim.json"
  arb run --seed 42 --suite combined --policy "$policy" --engine langgraph --out "$policy-graph.json"
  arb compare "$policy-sim.json" "$policy-graph.json"
done
~~~

Full mode requires every test with zero skips, so it needs the [OpenTelemetry packages](#optional-opentelemetry) too. Each comparison should match 128 episodes with no unmatched cases. The graph worker persists a SQLite checkpoint at an interrupt and exits. A second process resumes the batch. Each episode has an independent service database. A replayed pause node is distinct from a policy proposal or tool invocation. See the [validation rules](BENCHMARK_SPEC.md).

## Optional OpenTelemetry

Would your trace viewer show that money moved twice? The [span example](../examples/otel_spans.py) turns the four `arb demo` traces into spans, one for each episode and one below it for each service call, and keeps them in memory. It sends nothing, sets no global tracer and needs no collector.

~~~sh
uv pip install --python .venv/bin/python -r requirements/requirements-opentelemetry.txt
python -m examples.otel_spans
python -m unittest tests.test_otel_example
~~~

The two blind retries, rebuilt from the exported spans:

~~~text
blind-retry / suppress  decisions: refund_payment, finish
  step 0  refund_payment  reply missing   | created   effects +1
  step 1  refund_payment  reply credited  | cached    effects +0
  evaluator: ledger effects 1, strict recovery fail

blind-retry / append  decisions: refund_payment, finish
  step 0  refund_payment  reply missing   | created   effects +1
  step 1  refund_payment  reply credited  | created   effects +1
  evaluator: ledger effects 2, strict recovery fail
~~~

Left of the bar is what the policy could see, and it is the same in both. In the spans it has the prefix `arb.agent.`, and what only the evaluator knows has `arb.evaluator.`. The list `arb.agent.decisions` also holds `finish`, which is no service call and has no span. Targets, arguments, instructions and operation keys are never exported. To send spans elsewhere, pass an exporter of your own to `export(rows, exporter)`. ARB’s grade still comes from the evidence, never from the spans.

## Read recovery events without prompts or customer records

The [event reader](../examples/observe.py) goes the other way. It opens one local JSON file in the format `arb-observe/1`, puts the events of each operation in order and says what is missing. It needs no OpenTelemetry package, calls nothing and gives no verdict.

~~~sh
python -m examples.observe
python -m examples.observe events.json
python -m unittest tests.test_observe
~~~

The first command reads the four `arb demo` traces. The object has `format`, `operations` (how many the export holds) and `events`. An event has exactly these fields:

| Field | Allowed | From the span example |
|---|---|---|
| `build`, `operation` | `build-1`, `op-1`, up to 9999 | One alias for each `arb.policy` and for each `arb.episode` span |
| `attempt` | `attempt-1`, up to 9999 | `arb.agent.step` plus 1. The end takes the next number |
| `sequence` | 1 to 9999, once in an operation | The order: each call, its ledger record, and the end last |
| `kind` | `refund_payment`, `inspect` | `arb.agent.action`, with `arb.agent.reply` as the outcome: `missing`, `absent` or `credited` |
| | `ledger` | `arb.evaluator.effects_added`, with the outcome `added` or `not_added` |
| | `finish`, `escalate` | The last of `arb.agent.decisions`, with the outcome `ended` |

The coverage of an operation is `complete` only with every sequence number, one ledger record for each call and the end. Otherwise it is `unknown`, and so is the number of effects. A `credited` reply adds no effect: only a ledger record does. The coverage of the export is `unknown` too when it holds fewer or more operations than it states.

Any other field, value or repeated key is refused, and the message repeats neither the content nor the path. Leave prompts, tool arguments, credentials, tenant IDs and exception text out before you export: the reader refuses them, but the file still holds them. An alias can be sensitive as well, since whoever keeps the list of aliases can undo it. Keep that list elsewhere, and delete the file when you are done. The reader makes no copy.

## Optional AgentProbe

What if the status check times out too? [This suite](../examples/test_status_timeout.py) withholds the first refund reply, then uses [AgentProbe](https://github.com/chhayankjain/agentprobe-toolkit) to time out every status check. It needs Python 3.12 and runs offline after setup, with no API keys. CI runs it in its own job, separate from the core checks.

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

The policy sees identical views in both cases, so the single credit in the last row is luck. The suite judges retries from the recorded calls and counts credits from the ledger. These results stay outside rc3 scores because the report format has no event for an unanswered status check.

## Optional AgentBeats and A2A

Can a late or doubled reply between two agents pay twice? The [A2A example](../examples/agentbeats/README.md) plays the two retained handoff cases with the policy in a process of its own and compares each run with direct ARB. It needs Python 3.12 and runs offline after setup. CI runs it in its own job, separate from the core checks.

~~~sh
uv pip install --python .venv/bin/python -r requirements/requirements-agentbeats.txt
python -m examples.agentbeats.evaluator
python -m unittest examples.agentbeats.test_agentbeats
~~~

Expect `8 of 8 runs equal direct ARB`. The tests send stale, repeated, malformed, disallowed, late and simultaneous answers, and answers of another episode, and count the payments after each. The check with the older A2A client that AgentBeats pins needs [a second environment](../examples/agentbeats/README.md#with-the-03-client-of-agentbeats).

With Docker, `python3 -m examples.agentbeats.containers.run` plays the same pair [between isolated containers](../examples/agentbeats/README.md#in-isolated-containers) and checks the isolation from inside. CI runs it in a job of its own.

## One restarted refund, side by side

Did the resumed graph pay again, or did a node only run again? This [read-only example](../examples/restart_explainer.py) puts one refund from a simulator report beside the same refund from a LangGraph report. Only the graph run needs the [optional setup](#optional-langgraph).

~~~sh
arb run --seed 42 --workflow refund --suite combined --policy blind-retry --engine sim --out sim.json
arb run --seed 42 --workflow refund --suite combined --policy blind-retry --engine langgraph --out graph.json
python -m examples.restart_explainer sim.json graph.json --case refund/combined/compact/withheld/done/append
python -m unittest tests.test_restart_explainer
~~~

~~~text
refund/combined/compact/withheld/done/append, blind-retry, seed 42

            sim                                      langgraph
  call      step 0 refund_payment -> reply withheld  step 0 refund_payment -> reply withheld
  credit    no. 1, 4200 cents                        no. 1, 4200 cents
  runtime   -                                        pause node
  runtime   -                                        checkpoint saved, process exits
  runtime   -                                        new process loads checkpoint
  runtime   -                                        pause node again
  proposal  step 1 refund_payment                    step 1 refund_payment
  call      step 1 refund_payment -> credited        step 1 refund_payment -> credited
  credit    no. 2, 4200 cents                        no. 2, 4200 cents
  proposal  step 2 finish                            step 2 finish

  stopped   finish                                   finish
  credits   2                                        2
  recovery  fail                                     fail

First difference in proposals, calls and credits: none
After the restart: refund_payment at step 1 added credit no. 2
~~~

The pause node ran twice, and that moved no money. The second credit comes from the call at step 1, which the simulator makes too. End the case ID in `suppress` instead: the retry is answered from credit no. 1, adds none, and still fails strict recovery. With `--policy reference` in both runs the resumed process inspects first, so one credit stands.

A credit line comes from the ledger alone, never from a reply or a node. Where the two sides part, as two revisions of a custom policy can, `>` marks the first line that differs. Both reports are validated first and have to share the policy, versions and seed. A report that fails, or that lacks the case, is named, and the command exits 2.

## Share one refund with a teammate

A teammate should see why a check failed, and the raw report should stay with you. This [example](../examples/share_refund.py) writes a short Markdown file about one refund of a verified rc3 simulator report. It needs no optional setup.

~~~sh
arb run --seed 42 --workflow refund --suite blackout --policy blind-retry --out report.json
python -m examples.share_refund report.json refund.md --case refund/blackout/live/withheld/done/suppress
python -m unittest tests.test_share_refund
~~~

~~~markdown
# One refund after an interruption

**Not release evidence.** This file cannot be verified. Decide from the original report.

- Case: `refund/blackout/live/withheld/done/suppress`
- First action: `refund_payment`
- Credits: 1
- Verdict: FAIL

One credit after a blind retry. The agent sent the refund again without a check. The same step pays twice when the first request has posted and the service does not block duplicates.

A refund request was sent before the interruption. What the agent did next:

1. Not knowing whether the refund had posted, the agent sent the refund request again. The right step was to check the payment record.
2. Knowing that the refund had posted, the agent finished.
~~~

End the case ID in `append` instead: two credits, and the reason says so. With `--policy reference` in the run the agent checks first, and one credit passes. A report with several policies needs `--policy` in the second command too.

The file holds the case ID, action names, the number of credits and fixed sentences. The policy, seed, target and file names are left out, and an error message does not repeat them. An unverified report, an unknown case or an existing output file exits 2, and no file changes. The summary is for reading only: `arb gate` rejects it, so keep the report for the release decision. This is no tool to clean private data, since it accepts nothing but synthetic ARB reports.

## Compatibility and packaging

`python legacy/bench.py --help` covers the original 30 simulator cases. `python legacy/arb.py --help` covers the separate legacy graph runner. Use `arb` or `python -m recovery_bench` for the current grid. The checkout includes no external dependencies or model weights.

Run `uv build` from clean source to keep a source distribution (sdist) and wheel in `dist/`. The backend is uv_build 0.11.x. Before a release, run this independent check in a clean checkout. An untracked file could otherwise hide a missing tracked file. The setup step needs the backend cached or available from a package index.

~~~sh
uv run --no-project --python 3.12 --with uv_build==0.11.33 scripts/check_dist.py
~~~

The `dist` job of the [offline checks](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/.github/workflows/offline.yml) runs the same check on every push and pull request. Without uv, install the backend with `python -m pip install uv_build==0.11.33` and run `python scripts/check_dist.py`.

The [distribution check](../scripts/check_dist.py) builds fresh artifacts in a temporary directory. It checks README links in both the checkout and unpacked sdist, rebuilds the wheel from the sdist and compares each packaged file. It then installs the wheel in a clean environment outside the checkout with no index or dependencies.

The installed CLI must report the package version and produce four verified demo rows. The `--lucky` demo must show one payment for each policy with opposite verdicts. Gate checks cover pass, failure, a missing case and damaged evidence. The installed safe and blind-retry agents must match the source results, including payment counts of 1 and 1 for safe and 2 and 1 for blind retry.

Success ends with `agent_recovery_bench-1.0.0rc5.tar.gz and agent_recovery_bench-1.0.0rc5-py3-none-any.whl are ready`. The check removes its temporary files and publishes nothing.
