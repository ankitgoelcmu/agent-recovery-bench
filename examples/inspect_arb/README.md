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

## Run both policies offline with the Inspect CLI

Use the pinned checkout and environment above. After installation you can
disconnect from the network. Save the following as `scripted_cli.py` in the
repository root. It registers a local provider before starting Inspect's CLI.
The zero token counts are placeholders that prevent a tokenizer download.

```python
import json
from importlib.metadata import distribution

from inspect_ai.model import ModelAPI, ModelOutput, ModelUsage, modelapi

from arb_recovery_lab.examples.agent_pair import SCRIPTS
from arb_recovery_lab.policies import builtin


@modelapi(name="arbscript")
class Script(ModelAPI):
    async def generate(self, input, tools, tool_choice, config):
        view = json.loads(input[0].text.split("\n", 1)[1])
        action = builtin(SCRIPTS[self.model_name])(view)
        output = ModelOutput.from_content(model=self.model_name, content=action)
        # Placeholders only. No model tokens are measured.
        output.usage = ModelUsage(input_tokens=0, output_tokens=0, total_tokens=0)
        return output


cli = next(e for e in distribution("inspect-ai").entry_points if e.name == "inspect")
raise SystemExit(cli.load()())
```

On Linux or macOS, run both policies with a fresh tokenizer cache for each.
Each run gets a new log directory. Inspect can exit with code 0 even when
an evaluation errors, so check the log status separately from the score.
The subshell exits with status 1 if setup or evaluation fails, or if the
cache contains files and `rmdir` fails. Keep the logs local.

```sh
(
  export INSPECT_EVAL_CTL_SERVER=false
  mkdir -p logs || exit 1
  for policy in safe blind-retry; do
    log_dir=$(mktemp -d "logs/$policy.XXXXXX") || exit 1
    TIKTOKEN_CACHE_DIR=$(mktemp -d) || exit 1
    export TIKTOKEN_CACHE_DIR
    .venv-inspect/bin/python scripted_cli.py eval examples/inspect_arb/task.py@arb_retained \
      --model "arbscript/$policy" --sample-id 1,2 --display plain \
      --log-dir "$log_dir" || exit 1
    .venv-inspect/bin/python - "$log_dir" <<'PY' || exit 1
import sys
from inspect_ai.log import list_eval_logs, read_eval_log

logs = list_eval_logs(sys.argv[1])
if len(logs) != 1:
    raise SystemExit(f"Expected one evaluation log, found {len(logs)}")
log = read_eval_log(logs[0], header_only=True)
if log.status != "success":
    raise SystemExit(f"Evaluation status: {log.status}")
PY
    rmdir "$TIKTOKEN_CACHE_DIR" || exit 1
  done
)
```

Compare the results with the smoke test above. Sample 1 has a posted payment
and sample 2 has none. Safe passes both (mean 1) with one payment each.
Blind retry fails both (mean 0), with two payments in sample 1 and one in
sample 2. This expected zero is a completed evaluation. Check the score
metadata for each sample's actions, grade and verdict.

## Registration status

The adjacent YAML is a draft only. After Stage 2 and maintainer review,
verify the pinned revision against the current Inspect Evals register
schema and supply any required
publication metadata. Track an external submission and an accepted public
listing separately. Neither has happened as part of this example.
