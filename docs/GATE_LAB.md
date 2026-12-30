# Check saved AGENT, Recovery Lab and workflow results

Choose a plan **before** running the build. The gate replays the evidence offline. Exit **0** means every required case passed, **1** means a verified required failure and **2** means the run is invalid or incomplete. Only 0 should allow release.

Install rc5 with Python 3.12+ and SQLite in a fresh environment. Run the examples in order in the same POSIX shell. After installation they run offline without a checkout, model or API key.

~~~sh
python -m pip install agent-recovery-bench==1.0.0rc5
arb capabilities --json
~~~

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
arb agent --agent safe --build-id demo-1 --out "$work/agent.json"
arb gate --plan "$work/agent-plan.json" "$work/agent.json"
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
arb gate --plan "$work/lab-plan.json" "$work/lab.json" || status=$?
echo "Gate exit $status"
~~~

Expect **fail (1)** with `absent-retained-handoff-lost` in `failed`. The final two lines display an intentional failure for this demo. In CI, run the gate directly so its exit code blocks release.

Lab supports one policy or `adapter/<label>`, the default expense domain and a complete frozen `core`, `stress` or `all` suite. Every declared trial must replay. A required case fails if any trial fails it. The Lab report records its schema and policy label but has no build ID. The [GitHub Action](ACTION.md#check-a-saved-agent-pair) checks AGENT pairs and Lab reports with the same plans.

## Check a rollback or a checkout

The customer cancels, and the refund is done. Is the stock free again? The [payment-only policy](../arb_recovery_lab/README.md#rollback-and-checkout) forgets it in four of 15 checkout cases. This plan requires two of the 15.

~~~sh
cat > "$work/checkout-plan.json" <<'JSON'
{
  "schema": "arb-workflows/1",
  "domain": "checkout",
  "policy": "payment-only",
  "required_cases": ["ship-applied-continue", "reserve-applied-cancel"]
}
JSON
python -m arb_recovery_lab.workflows run checkout --policy payment-only --out "$work/checkout.json"
status=0
arb gate --plan "$work/checkout-plan.json" "$work/checkout.json" || status=$?
echo "Gate exit $status"
~~~

Expect **fail (1)** with `reserve-applied-cancel` in `failed`. The reference releases the stock and gives **pass (0)**:

~~~sh
sed 's/payment-only/reference/' "$work/checkout-plan.json" > "$work/reference-plan.json"
python -m arb_recovery_lab.workflows run checkout --policy reference --out "$work/reference.json"
arb gate --plan "$work/reference-plan.json" "$work/reference.json"
~~~

Now take out the last case, which the plan does not require. Expect **invalid (2)**:

~~~sh
python - "$work/reference.json" "$work/partial.json" <<'PY'
import json, sys
report = json.load(open(sys.argv[1]))
report['rows'].pop()
json.dump(report, open(sys.argv[2], 'x'))
PY
status=0
arb gate --plan "$work/reference-plan.json" "$work/partial.json" || status=$?
echo "Gate exit $status"
~~~

`domain` is `rollback` or `checkout`, and one plan covers one of them. `policy` is one built-in policy, or `adapter/local` for a report of your own adapter. The label is the same for every adapter and the report has no build ID, so make it in the job that built the adapter. The report has to hold that policy alone, with every case of the domain in its order, and every case must replay. The default comparison of three policies is therefore invalid here. The gate never loads an adapter. The [GitHub Action](ACTION.md#check-a-checkout-or-a-rollback) reads the same plans.
