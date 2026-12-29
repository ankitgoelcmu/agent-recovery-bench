# Check your own agent in your own project

An employee’s reimbursement receipt is missing, and your release changes how the agent recovers. This synthetic project checks the agent it just built with a separate ARB checkout.

| File | Purpose |
| --- | --- |
| `refunds.py` | The app’s own decision. |
| `refund_worker.py` | The adapter. It translates ARB’s public view and calls `refunds.py`. |
| `release_plan.json` | The cases that a release needs, and the name of the agent. Keep it under team control. |
| `check_build.py` | Runs the agent, then the gate. |
| `recovery-check.yml` | The workflow for `.github/workflows/`. |

## Try it offline

Use Python 3.12+ in a POSIX shell at the root of an ARB source checkout. The IDs are fake.

```sh
work=$(mktemp -d)
cp -R examples/consumer "$work/app"
export GITHUB_SHA=c0ffee0000000000000000000000000000000000 GITHUB_RUN_ID=7001 GITHUB_RUN_ATTEMPT=1
python "$work/app/check_build.py" --arb .
```

Expect exit 0 and one payment in each case. In `$work/app/refunds.py`, change `return 'inspect_payment'` to `return 'pay'` and run the last command again. Expect exit 1. The agent paid before it knew whether the first payment had posted. Undo the change, and the check passes again.

| Change | Exit | Verdict |
| --- | --- | --- |
| None | 0 | pass |
| The agent pays without a check | 1 | fail |
| `check_build.py` runs the bundled `my_agent.py` | 2 | invalid |
| The report comes from attempt 1, and this is attempt 2 | 2 | invalid |
| The agent exits, or the runner leaves no report or half of one, also with exit 0 | 2 | invalid |
| A job variable is missing | 2 | invalid |
| `release_plan.json` has a key twice, at any level, or is no JSON object | 2 | invalid |
| `--arb` names a folder without ARB, with or without another copy on `PYTHONPATH` | 2 | invalid |

Only exit 0 allows a release.

## Use it in your project

1. Copy the files to the root of your repository and the workflow to `.github/workflows/`. Set the repository variable `ARB_SHA` to a reviewed 40-character ARB commit.
2. Call your agent from `refund_worker.py`. To rename the file, change `ADAPTER` in `check_build.py` and `agent` in the plan too. Choose a name that no bundled example has.
3. Make the check required.

The build ID is `<commit>-<run ID>-<attempt>`, taken from the job and passed to the runner. The gate compares it with the one in the report. This catches a mix-up. It does not prove who wrote the report. ARB knows the agent by its file name alone, and adapters are not sandboxed, so load only trusted code.
