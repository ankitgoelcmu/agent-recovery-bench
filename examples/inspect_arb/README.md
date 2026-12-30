# Retained handoff pair in Inspect

This optional example compares Inspect's scripted mock model with ARB's
direct MCP runner. All payments are synthetic. No provider key, API call
or external service is required for the smoke test.

The [merged adapter](https://github.com/ankitgoelcmu/agent-recovery-bench/tree/571364e721974ab568c32d63b9db1911139a71d4/examples/inspect_arb) is included on `main`. For a reproducible run, start in a fresh clone and check out the revision that introduced the example.

```sh
git clone https://github.com/ankitgoelcmu/agent-recovery-bench.git
cd agent-recovery-bench
git checkout --detach 571364e721974ab568c32d63b9db1911139a71d4
```

Run the remaining commands from the repository root. Install dependencies in an isolated environment:

```sh
uv venv --python 3.12 .venv-inspect
uv pip install --python .venv-inspect -e . inspect-ai==0.3.298
```

On Windows PowerShell:

```powershell
.\.venv-inspect\Scripts\python.exe examples/inspect_arb/smoke.py
```

On Linux or macOS:

```sh
.venv-inspect/bin/python examples/inspect_arb/smoke.py
```

Use normal Python with assertions enabled. The baseline runs both policies
in subprocesses. The blind retry control deliberately returns exit code 1.
Expect `safe OK`, `blind-retry OK` and `incomplete OK`. The smoke test
stores Inspect logs and control files in a temporary directory.

| Script | First action | Payments (posted / absent) | ARB verdicts |
| --- | --- | --- | --- |
| safe | inspect_payment | 1 / 1 | pass / pass |
| blind-retry | pay | 2 / 1 | fail / fail |
| invalid reply | none | unknown | incomplete / incomplete |

The task uses two numeric sample IDs with the same instruction. The solver
passes only the instruction and Session.view() to the model. The smoke
test compares every observed input with public views reconstructed from
the direct traces. These checks cover the scripted cases, not arbitrary
model providers. The built-in scripts are trusted local code.

The Inspect scorer replays accepted actions in a fresh ARB Session and
calls Session.row() for the full grade. The smoke test checks action order,
first decision, grade (including payment count) and verdict against the
direct run. Invalid replies stop the solver. Unfinished sessions get no
grade. The mean is the fraction passing, with incomplete samples scoring
zero and distinguished from failures in the score metadata.

## Registration status

The adjacent YAML is a draft only. After Stage 2 and maintainer review,
verify the pinned revision against the current Inspect Evals register
schema and supply any required
publication metadata. Track an external submission and an accepted public
listing separately. Neither has happened as part of this example.
