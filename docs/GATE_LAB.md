# Check saved AGENT and Recovery Lab results

Choose a plan **before** running the build. The gate replays the evidence offline. Exit **0** means every required case passed, **1** means a verified required failure and **2** means the run is invalid or incomplete. Only 0 should allow release.

Run both examples in the same POSIX shell from the root of the current source checkout with Python 3.12+ and SQLite. The commands use the checkout directly. No model, API key or installation is needed. The [published rc4 gate](GUIDE.md#require-specific-cases-before-release) accepts only rc3 simulator reports.

## Check a scripted agent

The agent has lost a payment receipt. Both cases start alike, but only one payment posted before the handoff. This plan requires safe recovery in both cases.

~~~sh
work=$(mktemp -d)
cat > "$work/agent-plan.json" <<'JSON'
{
  "schema": "arb-agent/0.1",
  "suite": "retained",
  "versions": {"arb": "1.0.0rc3", "lab": "0.1.0", "mcp": "2025-11-25"},
  "agent": "safe",
  "model": "scripted",
  "build_id": "demo-1",
  "required_cases": ["posted-retained-handoff-lost", "absent-retained-handoff-lost"]
}
JSON
python -m recovery_bench agent --agent safe --build-id demo-1 --out "$work/agent.json"
python -m recovery_bench gate --plan "$work/agent-plan.json" "$work/agent.json"
~~~

Expect **pass (0)**. The saved `arb` version identifies the rc3 simulator used by this build. The gate checks both episodes in either order, replays the actions and recomputes the grades. A different build ID, a timeout, a missing verdict or a grade that disagrees with replay produces **invalid (2)**.

For [your own agent](../arb_recovery_lab/MCP.md#test-your-own-agent), use `--adapter worker.py` instead of `--agent safe`. Set `agent` to `worker`, `model` to `local-adapter` and supply the same build ID in the plan and command. The gate never loads that file. Build IDs and adapter labels are declarations. Generate the result in the same job as the build being checked.

## Catch a failure with one payment

The original payment never posted. Blind retry pays exactly once, but the agent had neither checked for a previous payment nor confirmed fresh approval.

~~~sh
cat > "$work/lab-plan.json" <<'JSON'
{
  "schema": "arb-lab/0.1",
  "suite": "core",
  "policy": "blind-retry",
  "trials": 1,
  "trial_kind": "scripted",
  "required_cases": ["absent-retained-handoff-lost"]
}
JSON
python -m arb_recovery_lab run --suite core --policy blind-retry --out "$work/lab.json"
status=0
python -m recovery_bench gate --plan "$work/lab-plan.json" "$work/lab.json" || status=$?
echo "Gate exit $status"
~~~

Expect **fail (1)** with `absent-retained-handoff-lost` in `failed`. The final two lines display an intentional failure for this demo. In CI, run the gate directly so its exit code blocks release.

Lab supports one policy or `adapter/<label>`, the default expense domain and a complete frozen `core`, `stress` or `all` suite. Every declared trial must replay. A required case fails if any trial fails it. The Lab report records its schema and policy label but has no build ID. The [GitHub Action](ACTION.md#check-a-saved-agent-pair) checks both formats with the same plans.
