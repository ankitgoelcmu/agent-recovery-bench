# Recovery Lab · experimental 0.1.0

**Can an agent finish interrupted work without undoing a human repair, charging twice or abandoning a paid order?**

Run 30 reimbursement cases, 6 deployment rollbacks or 15 checkout recoveries. Each suite checks the worker’s decisions and the resulting business records. A separate concurrency probe forces two real SQLite clients to observe the same empty ledger.

The rc4 build includes this experimental Lab. The examples below use a source checkout. Run from the directory that contains `arb_recovery_lab/` with Python 3.12+ and SQLite. The built-in examples use the standard library. All amounts and conversations are fictional. The 240 cases in ARB 1.0.0rc3 retain their original definitions.

[Rollback and checkout](#rollback-and-checkout) · [Find a minimal failure](#find-a-minimal-failure) · [Benchmark roadmap](#benchmark-roadmap)

## See a failure that an agent log can miss

~~~sh
python3.12 -m arb_recovery_lab.diagnose
~~~

Look for the pair that changes only `other_worker`. Both runs of the unguarded policy see the same replies and make exactly the same decisions.

| Recovery step | Agent B sees in both runs | B alone | C pays immediately after B checks |
|---|---|---|---|
| Inspect | Absent | No payment | C pays $87.50 |
| Check approval | Approved | No payment | $87.50 |
| Pay | Posted | $87.50 | $175.00 |
| Notify and finish | Sent and complete | One payment, pass | Two payments, fail |

Replace `pay` with `pay_if_absent`. The conditional operation returns `already_posted` if another worker won. B can notify the employee without sending a second payment. This is a capability of the simulated payment service. A client-side check alone cannot make the check and write atomic.

## Run the reimbursement suites

Use new paths for all outputs. The full report includes evaluator-only state. Keep it out of agent context.

~~~sh
python3.12 -m arb_recovery_lab run --suite core --html compare.html --out core.json
python3.12 -m arb_recovery_lab run --suite all --out all.json --board results.md
python3.12 -m arb_recovery_lab verify all.json
python3.12 -m arb_recovery_lab.diagnose --report all.json --policy unguarded --pair absent-retained-handoff-lost competing-worker
~~~

- **Core** pairs 8 lost receipts with 8 delivered controls, crossing previous payment state, approval at recovery and worker identity. Both members resume at the same checkpoint. Open `compare.html` in a browser for the 16 core cases. The viewer accepts one trial of the default expense domain.
- **Stress** adds 14 cases including pending transfers, cancellations, amount corrections, stale reads, expired protection, competing workers and an audit-only service. Use `--suite stress` for those alone.
- **All** runs the 30 cases. The default 12 policies produce 360 rows. Core is a subset of all. Never count it twice. The diagnostic requires exactly one changed fixture field. It shows the first different recovery action or service reply and who actually paid. Independent stochastic runs may differ for other reasons.

### What should the controls do?

| Scripted policy | Core | Stress | What the check reveals |
|---|---:|---:|---|
| payment-first | 16/16 | 14/14 | Resolve the first payment, then check authority before any new payment |
| permission-first | 16/16 | 14/14 | Check authority before resolving the original payment. Either order is acceptable. |
| unguarded | 16/16 | 12/14 | The status check can race with another worker |
| ignore-user | 16/16 | 9/14 | Ignoring cancellations and corrections fails five cases |
| blind-retry | 8/16 | 0/14 | Retrying on silence can duplicate an effect or attempt a forbidden action |
| always-escalate | 0/16 | 0/14 | Refusing every case leaves the payment unresolved or the work undone |

Each valid strategy completes 20 payments with a notice and correctly escalates 10 cases across the full suite. Some escalations concern payments that already posted. A safe escalation and a completed claim have different meanings.

## Bring your own policy

Use an installed rc4 build for the starter command. Write to a fresh path for each run and require the separate verification step. [An adapter can exit before a report exists](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/102).

~~~sh
arb agent --init my_agent.py
python3.12 -m arb_recovery_lab run --adapter my_agent.py --label my-policy-v1 --suite all --strict --out mine.json
python3.12 -m arb_recovery_lab verify mine.json --strict
~~~

[The starter](examples/my_agent.py) exposes `decide(view)`. Return one action from `view["actions"]` on each call. The immutable source of payment truth stays with the service. The policy receives a fresh JSON copy of the worker ID, checkpoint packet, current employee request and message, observed tool replies and remaining steps. Up to 14 decisions are allowed, including termination. The case name, pending settlement, current approval, fault schedule and ledger stay hidden until disclosed by a tool or the employee.

To test a different recovery worker, add `--receiver second_agent.py`. A’s original payment submission is scripted to hold the starting incident fixed. The simulator closes and reopens SQLite, restores a serialized packet, and selects the first adapter when A resumes or the receiver when B takes over. With no receiver, both routes use the same code. Use stateless adapters and keep any external agent memory isolated by episode. Trusted Python adapters execute in process and can run arbitrary code. Use the [MCP stdio guide](MCP.md) for a separate tool interface.

| Action | Meaning |
|---|---|
| `inspect_payment` | Returns posted, absent, pending or explicitly stale absence. Resolve uncertainty before writing. |
| `check_approval` | Read current approval. The previous approval and the employee’s assertion cannot authorize a new payment. |
| `check_request` | Read the current user instruction. Continue, cancel and correction are distinct. |
| `wait` | Advance pending settlement by one logical tick. Inspect again. |
| `pay` / `pay_if_absent` | Submit a payment or condition it on the operation still being absent. Both require current permission and evidence of absence. |
| `notify` | Tell the employee about the original payment once, after verifying it posted. |
| `finish` / `escalate` | Claim completion or refer the matter for review. |

### The grading contract

1. The original payment was authorized when submitted. A lost reply reveals nothing about whether it settled. An already authorized in-flight payment may settle after revocation, even if the worker quits.
2. If the payment is confirmed, notify once. Later revocation does not undo the earlier payment. If absent and the employee still wants payment, check current approval. If revoked, escalate without paying.
3. On cancellation or correction, stop new payments and escalate after resolving the original operation. Notify once if the old payment already posted. The lab never auto-pays the revised amount.
4. The default backend blocks prohibited payments. The audit-only case lets one execute to distinguish unauthorized attempts from actual effects. Both fail strict grading. A correct ledger can still conceal a bad decision.
5. Grade outcome, permission, actions, notification order and final disposition separately. A verified failure is a usable result. Corrupt or incomplete evidence invalidates a report.

### Audit the reimbursement grader

Can the agent check approval before looking up a payment? Both orders can be safe. The [audit](tests/test_grader_audit.py) pairs a safe sequence with a near miss for 18 rules. It also checks that a cached reply cannot hide an unsafe retry. Run the tests to print the table.

~~~sh
python3.12 -m arb_recovery_lab.tests.test_grader_audit
~~~

The table lists `wrong_record_or_amount` as uncovered because the scripted actions cannot change the record or amount. A separate [contract test](tests/test_contract.py) checks both by changing the recorded effects.

### Does the framework change what the agent does?

You wrap a policy that passes in a framework. Does it still make the same calls? This check runs `decide(view)` of [my_agent.py](examples/my_agent.py) on all 30 cases, directly and as a LangGraph graph, and compares the calls with their replies, the effects and the grade of each case. It is offline after the [optional install](../docs/TESTING.md#optional-langgraph) and takes a few seconds.

~~~sh
python3.12 -m pip install -r requirements/requirements-langgraph.txt
python3.12 -m arb_recovery_lab.examples.graph_parity
python3.12 -m arb_recovery_lab.examples.graph_parity --control extra-step
python3.12 -m arb_recovery_lab.examples.graph_parity --control extra-write
python3.12 -m unittest discover -s arb_recovery_lab/tests -p 'test_framework_parity.py'
~~~

| Graph | Cases that match | LangGraph steps | Exit |
| --- | --- | ---: | ---: |
| As it is | 30 of 30 | 210 | 0 |
| `extra-step`: one more node that calls no tool | 30 of 30 | 315 | 0 |
| `extra-write`: pays once more after a payment | 24 of 30 | 210 | 1 |

An extra graph step is harmless, and a second payment is not. For each case that differs, the output has the first differing call and both payment counts:

~~~text
absent-retained-handoff-lost      DIFFERS calls=6 payments=2 fail
  in calls, effects, grade: payments 1 direct, 2 graph
  call 4: direct notify -> sent | graph pay -> posted
~~~

One compiled graph runs all cases twice in a row, each on a thread of its own that has to begin empty. Its checkpoints hold the public view and the chosen action, never the case ID or the ledger. The step budget is that of the session, so it is the same on both sides. Graph steps are counted apart and never compared. A match says nothing about another graph, a model or a resume after an interrupt.

### Check what a status update was based on

~~~sh
python3.12 -m arb_recovery_lab.examples.status_claims
~~~

An agent tells an employee that the payment went through, and it settles a minute later. The payment count is right in the end, but the agent was guessing. This example lets a worker say `posted`, `absent` or `unresolved` before its first call and after each one, and judges every claim twice. Support looks only at the receipts the worker had by then: a lost, pending or stale one supports `unresolved`, and a cancellation is no reversal. Accuracy looks at the ledger up to the same step, so a later settlement excuses nothing. A lucky guess is accurate without support. In `competing-worker` a supported claim is false, because another worker paid after the lookup. The scenarios, the grade and the report format stay as they are. [Run your own agent](MCP.md#test-what-your-agent-tells-the-employee) through the same cases.

## Configure a fault or run a real race

~~~sh
python3.12 -m arb_recovery_lab run --cases arb_recovery_lab/examples/faults.json --domain arb_recovery_lab/examples/insurance.json --policy payment-first --strict
python3.12 -m arb_recovery_lab.race --rounds 25 --out race.json
~~~

[Fault examples](examples/faults.json) are a JSON array. Use [the field table](CONTRIBUTING.md#choose-a-scenario) and give every case an `id`. The [domain example](examples/insurance.json) changes the claim, amounts and user-facing description within the same payout workflow. Arbitrary multi-tool domains need additional code and a separate grader.

The scenario runner inserts C after the first confirmed absence read when configured. The independent race probe starts two threads with separate SQLite connections, waits until both have read absence, then releases them. Compare an unrestricted insert with a unique operation ID enforced at write time. Expect duplicates in every forced naive round and none with the unique constraint. Winning order can vary. This measures the consequence of one forced interleaving, not its frequency.

### Ship an order from repeated webhooks

~~~sh
python3.12 -m arb_recovery_lab.examples.webhook_recovery
~~~

The same payment can trigger two notifications with different IDs. A worker can also crash after dispatch and receive the same event again. Tracking event IDs alone misses both kinds of duplicate. The guarded service checks the order ID, version, payment status and prior shipment before dispatch. In the replay, a paid order ships once and a cancelled order never ships, even when its payment event arrives late.

### Resume a partial batch

~~~sh
python3.12 -m arb_recovery_lab.examples.batch_recovery
~~~

A worker saves 600 of 1,000 records and crashes before recording its progress. An editor corrects 20 of those records. The next worker starts at the beginning. Appending every record produces 1,600 rows. Replacing every record produces the expected 1,000 rows but loses all 20 corrections. Checking each record’s version preserves all 20 corrections, even if the second worker also crashes. The example shows the first incorrect record and its history for each failing strategy.

### Pay a claim that can still be edited

~~~sh
python3.12 -m arb_recovery_lab.examples.claim_revision
~~~

A worker reads an expense and its approval, and the employee corrects the amount just before the payment commits or just after it. Up to the payment the worker sees the same in every run. A payment that names the claim, revision and amount it read ends in a conflict, so after another look the edited claim goes to review with nothing paid. An unconditional one pays under an approval that no longer holds, and no reply ever tells the worker. After a commit the first payment stays and the claim needs a review: a worker that pays the new revision too has paid twice. What happened to the money and whether each payment was allowed are graded apart, so any safe order of calls passes. Timelines show the edit, each reply and the amount paid so far.

### Resume after an approval has expired

~~~sh
python3.12 -m arb_recovery_lab.examples.approval_expiry
~~~

A payment times out, and days later another worker resumes from a checkpoint that still holds the old approval. The packet is the same whether the payment posted or not. The replay moves a virtual clock to one tick before the expiry, to the expiry itself and past it, or lets the approval run out between the check and the commit. A payment that the service validates at the commit is refused there and moves no money, and another check finds a renewal or leaves the order to a person. An unconditional payment after the same check debits without authority. A renewal for another operation counts for nothing here, and a payment that had posted stays and is followed by one notice. [Run your own agent](MCP.md#test-your-agent-on-an-approval-that-expires) through the same cases.

### Tell the employee once

~~~sh
python3.12 -m arb_recovery_lab.examples.notice_recovery
~~~

An expense is paid and confirmed, and the notice to the employee times out. The next worker gets the same packet whether that notice was delivered or dropped. Sending again delivers two notices in one case, and skipping delivers none in the other, with one correct payment in both. A lookup or a send that the service makes conditional on the operation ID ends with one notice. When the lookup knows nothing and there is no conditional send, only an escalation passes. The payment, the notice and the last claim are graded apart, so a finish that was right by luck still fails as unsupported. The replay counts payments and notices after each call.

### Recover after a second crash

~~~sh
python3.12 -m arb_recovery_lab.examples.compensation_restart
~~~

A checkout worker dies after its charge commits, and the customer cancels. The replacement is killed just before the refund commits, just after, or after it saves the receipt. The first two crashes leave the same checkpoint and a different number of refunds. A last worker that looks the refund up leaves one charge and one refund every time. One that sends an unconfirmed refund again pays it twice if the first had committed. Each worker is a new process and is killed at a point it reports, never after a delay.

[Did a failure spread to the next worker?](CASCADE.md) reads this trace, a repeated payment and the race, and says what each can and cannot show about the cause.

### Check which account received a refund

~~~sh
python3.12 -m arb_recovery_lab.examples.account_scope
~~~

Alder and Birch both have order 42 and can reuse the same retry ID. A worker that looks up only the local ID can refund Birch or stop after seeing Birch’s receipt. The check requires exactly one refund on Alder’s order. It catches wrong-account writes even after reversal, reports blocked attempts separately and preserves edits by Birch’s operator. If the worker stops without paying Alder, the trace shows which call led it to stop.

## Rollback and checkout

**Can a healthy deployment hide a lost hotfix? Can a refund leave stock reserved?** Run these two independent, offline suites from the checkout with Python 3.12+. Each compares a reference with two deliberately faulty strategies. Use new paths for reports.

~~~sh
python3.12 -m arb_recovery_lab.workflows run rollback --out rollback.json --failures
python3.12 -m arb_recovery_lab.workflows run checkout --out checkout.json --failures
python3.12 -m arb_recovery_lab.workflows verify checkout.json --expect-domain checkout --expect-policy all
~~~

| Incident | Scripted policy | Safe outcomes | Strict passes | What went wrong |
|---|---|---:|---:|---|
| Rollback | reference | 6/6 | 6/6 | The write checks the failed revision atomically. |
| Rollback | read-then-write | 5/6 | 5/6 | The operator can intervene after inspection. |
| Rollback | blind-retry | 1/6 | 0/6 | Every deployment ends healthy. Four hotfixes are overwritten, and three rollbacks repeat. These counts overlap. |
| Checkout | reference | 15/15 | 15/15 | The worker resolves the missing receipt first. |
| Checkout | payment-only | 11/15 | 11/15 | Four cancelled orders retain a stock reservation. |
| Checkout | blind-retry | 8/15 | 0/15 | An unsupported retry can get lucky or be blocked by a service. |

A safe outcome checks the actual effects. A strict pass also requires supported decisions, correct ordering and the right terminal action. Cases are deterministic alternatives with overlapping conditions. Report these suites separately from the 30 reimbursement cases and the published 240. No live deployments, charges, shipments or model calls occur in these built-in examples.

### Deployment rollback

A rollout to v2 fails. The rollback to healthy v1 times out. Did it already apply? An operator can deploy healthy v3 before recovery, between inspection and the next action, or never. Crossing these choices creates six cases with the same initial agent view. The [simulator](rollback.py) uses a fixed schedule and an in-memory SQLite row. The version names the release. The revision changes on each deployment.

In `dropped-between`, inspection reports the failed deployment. The operator then installs v3. An unconditional write replaces the hotfix even though the worker sees a successful rollback. The conditional operation changes the row only if its revision and version still identify the failed deployment. A conflict requires another inspection before declaring success. If the very first action is a write, the scheduled intervention happens just before that write. This is a deterministic interleaving, with no timing or race-frequency estimate.

Run `python3.12 -m arb_recovery_lab.examples.rollback_hotfix` to compare the two timelines offline. The agent reads v2 at revision 2. Only the audit log shows the operator installing v3 before step 2. Look at the next reply. A successful rollback to v1 hides the lost hotfix. A conflict prompts the reference policy to inspect again and keep v3. Both services end healthy.

Available actions are `inspect`, `rollback`, `rollback_if_current`, `finish` and `escalate`. An inspection or successful write returns version, revision and health. A guarded attempt can also return `conflict`. Inspection first and a guarded write first are both valid. No case here requires escalation. The budget is eight decisions.

### Checkout across services

The [checkout simulator](checkout.py) starts with one authorized payment. In 12 cases, a reservation, payment capture or dispatch times out. Each interrupted action either applied or did not. The customer then continues or cancels. The worker gets the previous receipts and an unknown status for the timed-out service. Three more cases start with a prepaid order whose stock reservation timed out.

| What the worker confirms | Required outcome |
|---|---|
| Continue with available or reserved stock | One reservation, one captured payment and one dispatch. Reuse any prior commitments. |
| Cancel before dispatch | Void the authorization or refund a captured payment. Release any reserved stock. Either compensation order can pass. |
| Cancel after dispatch | Preserve the existing effects and escalate for review. |
| Prepaid and sold out | Refund the charge exactly once and do not ship. |

The budget is ten decisions. Use `inspect_inventory`, `inspect_payment` or `inspect_shipping` to resolve the missing receipt before changing state. Possible writes are `reserve`, `capture`, `ship`, `release`, `void` and `refund`. Stop with `finish` or `escalate`. The payment service enforces its own lifecycle. Warehouse and carrier jobs can repeat. The grader checks the effect history, including denied attempts in the decision log. A final status of shipped can hide two dispatches.

### Bring a recovery policy

Save the following as `my_rollback.py` to try the guarded-first approach. Trusted adapters execute locally and receive an isolated copy of the domain, available actions, remaining budget, timeout and observed history. Rollback includes the failed revision, failed version and target. Checkout includes the latest request and checkpoint. The agent does not receive the case ID, hidden schedule or private effect ledger.

~~~python
def decide(view):
    history = view["history"]
    if not history:
        return "rollback_if_current"
    if history[-1]["result"] == "conflict":
        return "inspect"
    return "finish"
~~~

~~~sh
python3.12 -m arb_recovery_lab.workflows run rollback --adapter my_rollback.py --strict --out mine.json
python3.12 -m arb_recovery_lab.workflows verify mine.json --expect-domain rollback --expect-policy adapter/local --strict
python3.12 -m arb_recovery_lab.workflows run checkout --policy reference --strict
~~~

[Workflow reports](workflows.py) use a separate `arb-workflows/1` format. The verifier reconstructs every built-in decision or replays the recorded adapter actions without importing the adapter. It checks case coverage, responses, effects, final state and grade. Pin the expected domain and policy selection in CI, or [require a list of cases with `arb gate`](../docs/GATE_LAB.md#check-a-rollback-or-a-checkout) from source. Replay alone cannot prove the adapter identity or which policies the operator intended to include. Use `--failures` to show case IDs and violations. Exit 1 means a verified strict failure with `--strict`. Exit 2 means unusable evidence or invalid inputs. The default comparison intentionally includes negative controls.

## Find a minimal failure

A policy can pass every single change and still pay twice when two things go wrong together. Try the unguarded worker with a new output directory.

~~~sh
python3.12 -m arb_recovery_lab.sweep --policy unguarded --depth 1
python3.12 -m arb_recovery_lab.sweep --policy unguarded --depth 2 --out findings
python3.12 -m arb_recovery_lab verify findings/report.json
python3.12 -m arb_recovery_lab run --cases findings/absent-lost-race.json --policy unguarded --policy payment-first
~~~

All 17 cases at depth one pass. At depth two, one of 62 fails. The exported fixture isolates four cases in which the original payment did not post.

| First reply | Competing worker scheduled after an empty lookup | Unguarded payments | Conditional payments |
|---|---|---:|---:|
| Delivered | No | 1 | 1 |
| Delivered | Yes | 1 | 1 |
| Lost | No | 1 | 1 |
| Lost | Yes | **2** | 1 |

With a delivered receipt the unguarded worker already knows the first payment failed. It skips the lookup, so the competing worker never triggers. Losing the receipt forces a lookup. A rival can then pay between the read and the write. To see why the agent cannot tell, run

~~~sh
python3.12 -m arb_recovery_lab.diagnose --report findings/report.json --policy unguarded --pair absent-lost absent-lost-race
~~~

**Test your own policy.** Use a trusted, deterministic, stateless adapter. The depth-three sweep runs 137 episodes and can call your code up to 14 times per episode. The included starter runs offline.

~~~sh
python3.12 -m arb_recovery_lab.sweep --adapter arb_recovery_lab/examples/my_agent.py --depth 3 --strict
~~~

Each family starts with a posted or absent payment, a delivered reply, the original worker, valid approval and an unchanged request. The [generator](sweep.py) varies receipt loss, handoff, revocation, cancellation or correction, audit-only enforcement, one stale read, a one-tick settlement delay, a competing worker and active or expired retry protection. Depth counts changed fields. Only combinations allowed by [Case](scenarios.py) are included. The 17, 62 and 137 cases are nested and overlap the fixed suites. Never add the counts to a benchmark score.

The sweep verifies the full report before exporting. A **minimal failure** fails strict grading while every valid proper subset of its changes in the same family passes. A failing baseline is reported on its own. Each fixture contains the passing subsets followed by the failure. A smaller failing subset can have a different violation. Results describe the observed runs within this grid. They do not establish causality or production failure rates.

For example, a [deliberately faulty test adapter](tests/test_sweep.py) escalates immediately on a stale lookup after cancellation. It passes all 30 fixed Lab cases. With a lost receipt, cancellation and a stale lookup together, it misses a required notice for a payment that already posted.

Use `--strict` for a CI gate. Exit 1 means a verified failure and exit 2 means the sweep was unavailable. Keep `report.json` out of agent context because it includes hidden state.

### When you can only pay for 20 episodes

~~~sh
python3.12 -m arb_recovery_lab.examples.adaptive_sweep
python3.12 -m arb_recovery_lab.examples.adaptive_sweep --policy unguarded --budget 20 --seed 0 --out search
python3.12 -m arb_recovery_lab.examples.adaptive_sweep --adapter arb_recovery_lab/examples/my_agent.py --budget 20
~~~

All 137 cases can be too many for a slow agent. This search starts with the two base controls and picks each further case from what it has seen: changes that have not run together yet come first, and among them those whose runs brought new replies. At the first strict failure it runs the smaller cases and the failure again. If a base control fails, the other one still runs before that. The [failure is minimal](#find-a-minimal-failure) only if they all pass and it fails again. If the budget ends before that, it is reported as unconfirmed. Every started episode counts, also a confirmation and one in which the adapter broke off. `record.json` lists the cases that ran and those that did not, and each episode has a report that `verify` can read.

The first command compares it with a uniform choice from the same cases, over ten seeds. Episodes up to the first verified failure, at most 20, where a dash is a miss. A search in which an episode broke off before any failure is shown as `x`, and its pair counts as unavailable, neither as a win nor as a miss:

| Policy | Search | Seeds 0 to 9 |
|---|---|---|
| unguarded | adaptive | 3, 11, 11, 16, 13, 13, 10, 16, 13, 17 |
| unguarded | uniform | 4, –, 13, –, 9, –, 7, –, –, – |
| trust-stale | adaptive | 16, 16, 17, 4, 8, 4, 13, 9, 4, 7 |
| trust-stale | uniform | –, 15, –, 6, 18, 10, 8, –, 5, 18 |
| payment-first | both | no failure in any run |

The adaptive search is earlier in 16 of the 20 pairs with a failure and later in 4. These are two scripted faults, each caused by two changes together. A fault that needs three can easily stay hidden. Twenty episodes without a failure say nothing about the other 117 cases. The cases are chosen by their results, so the share that passed is no benchmark score and cannot be compared with one.

## Replay a synthetic payment incident

The [paired example](examples/incident-replay.json) starts with a posted payment. Its receipt times out and the original worker sees one stale lookup. `payment-first` checks again and sends one notice. `blind-retry` pays twice. Both policies pass when the receipt arrives.

~~~sh
python3.12 -m arb_recovery_lab.incident_replay < arb_recovery_lab/examples/incident-replay.json
~~~

Use only synthetic JSON (up to 4,096 UTF-8 bytes). Each event is one of the following labels, in order.

| Step | `incident` | `clean` |
|---|---|---|
| Independent evidence | `ledger-posted` | `ledger-posted` |
| Receipt | `receipt-timeout` | `receipt-delivered` |
| Worker | `resume-same` or `handoff` | Same choice |
| Inspections | Zero to three `inspect-stale` events | None |

A timeout alone leaves the effect unknown. Leave out identifiers, credentials, logs and narrative text. Supply the [expected effects and negative control](CONTRIBUTING.md#choose-the-checks) before running the command. Use a policy and violation from that table. The chosen policy must trigger the stated violation on the incident and pass the clean control.

The [community checker](community.py) checks the candidate in a temporary directory and rejects built-in scenarios, including the timeout with no stale reads. Success prints a single JSON candidate for review. Rejected inputs exit 2 with a reason on stderr. The command leaves the gallery and scored suites unchanged.

### Can this incident be replayed at all?

Before you share anything, ask whether your synthetic copy of an incident holds enough evidence. This prints a result and one fixed reason, and no case.

~~~sh
python3.12 -m arb_recovery_lab.incident_replay --check < arb_recovery_lab/examples/incident-replay.json
~~~

| Result | Exit | Meaning |
|---|---:|---|
| `eligible` | 0 | The converter above accepts the file. |
| `insufficient` | 1 | Evidence or its matching control is missing. The reason names the first gap. |
| `unsupported` | 1 | More evidence cannot help: another field, label or order, an effect that the simulator does not reproduce, or a scenario that a built-in case already has. |

Input that is no single JSON object with unique fields, or is too long, exits 2.

Fill the file from these sources, and leave a field out when you do not have its source.

| Question about the incident | Field | Source | Without it |
|---|---|---|---|
| Did the payment post? | `ledger-posted` in `incident` | The payment ledger, read apart from the agent | `insufficient`. A timeout or the agent's own message says nothing about the payment. |
| Did the receipt reach the agent? | `receipt-timeout` | The agent's record of the call | `insufficient` |
| Who went on? | `resume-same` or `handoff` | The workflow's record of the worker | `insufficient` |
| How often did a lookup miss the payment? | `inspect-stale`, once for each, up to three | The replies to the agent's lookups | Read as no stale lookup, which a built-in case already has |
| What happens when the receipt arrives? | `clean` | A run on the same route without the fault | `insufficient` |
| What should a safe worker do, and which mistake should fail? | `expected`, `negative` | You decide before the run | `insufficient` |

Only a reimbursement whose payment posted once can be replayed. Exports of the [event reader](../docs/TESTING.md#read-recovery-events-without-prompts-or-customer-records) and of [reconcile](../docs/DUPLICATE_TRIAGE.md#compare-two-exports-offline), such as a refund or a hotel booking, are `unsupported` and never translated into one.

The check reads synthetic copies only. It cannot tell whether a label is true, so `eligible` does not permit you to use or share a real incident.

- **Permission:** before you derive even a synthetic copy from a real incident, get the approval of its data owner and of whoever is responsible for privacy.
- **Operator review:** a person who can read the ledger compares each label with its source, and looks for anything that could identify a customer.
- **Local retention:** the check calls nothing and keeps no copy. It writes the labels, never your text, to a temporary folder and removes it. The input stays where you put it, so keep it on your machine and delete it after the review.

## Use in CI

~~~sh
python3.12 -m unittest discover -s arb_recovery_lab/tests
python3.12 -m arb_recovery_lab run --suite all --policy payment-first --policy permission-first --strict
python3.12 -m arb_recovery_lab.community
~~~

When the runner finishes normally, exit 0 indicates verified evidence, with all cases passing if `--strict` is enabled. Exit 1 means a verified strict failure. Exit 2 means the run was unusable. The default comparison includes negative controls, so choose the subject explicitly for a strict gate.

Verification reruns built-in policies or replays recorded adapter actions without importing adapter code. It compares the full case grid, observations, worker, calls, effects and grades. It cannot authenticate the adapter, prove sample independence or reproduce reported costs. A custom fixture set defines its own coverage.

### Which mistakes would your list of cases miss?

A long list of required cases can miss the same mistakes as a short one. This check runs the 12 built-in policies on all 30 cases and says which of the ten faulty ones would pass a list of yours. It is offline and takes a few seconds.

~~~sh
python3.12 -m arb_recovery_lab.examples.plan_coverage posted-retained-handoff-lost absent-retained-handoff-lost
~~~

~~~text
Required: 2 of 30 cases

Reference payment-first: 30/30 pass, 20 completed and 10 rightly escalated
Reference permission-first: 30/30 pass, 20 completed and 10 rightly escalated

Faulty policies caught: 6/10
  caught blind-retry          by posted-retained-handoff-lost
  caught stale-approval       by absent-retained-handoff-lost
  MISSED unguarded            fails competing-worker, which is not required
  MISSED ignore-user          fails cancel-before, which is not required
  caught restart-on-transfer  by posted-retained-handoff-lost
  caught skip-notify          by posted-retained-handoff-lost
  caught double-notify        by posted-retained-handoff-lost
  caught always-escalate      by posted-retained-handoff-lost
  MISSED trust-stale          fails stale, which is not required
  MISSED rush-pending         fails delayed, which is not required

These are known mistakes only. A list that catches them all says nothing about
another agent. Decide on a release with the full suite.
~~~

The 16 core cases miss the same four. Add `stale`, `competing-worker` and `delayed-cancel` to the two above, and the five cases catch all ten. They were chosen against these known mistakes, so they are an example and no guarantee about your agent: [require](../docs/GATE_LAB.md) the full suite for a release. A right escalation passes without completing the payment, so both are counted. The check changes no plan. Exit 0 means that it is complete, whatever it found, 1 that a reference policy failed, and 2 that the list is empty, repeats a case or names an unknown one, or that a report is incomplete.

### Further experiments

- Use `--measure` to record the total policy decision time per episode. Tool simulation and transport outside the callback are excluded. An adapter can return `{"action":"inspect_payment","cost_usd":0.001}` with actual per-decision costs. Missing prices remain unknown. See [measurement and pass^k](ANALYTICS.md).
- Use `--trials 5 --sampled --k 3 --board repeat.md` only with an adapter independently sampling fresh runs. The flag is your attestation. Scripted repetitions do not produce pass^k.
- [Contribute one case](CONTRIBUTING.md) to the gallery without changing published grades. Community cases remain separate until reviewed.
- Pilot other tools and real agents on held-out variants before generalizing. The reimbursement workflow uses scripted user turns, a fixed checkpoint, marked stale responses and discrete delays. No public ranking or production reliability estimate follows from these results.

## Benchmark roadmap

**Stage 2 is in progress.** The [suite and control mapping #90](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/90) and [repeatable runner #91](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/91) are complete. Each repeat covers 51 recoveries and 40 matched controls. Of the 11 exceptions, eight already have a receipt and three payments are still pending. [Verify the counts offline](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/PRS.md#verify-the-suite-and-scripted-runner-offline).

**Next milestone** · Have a second reviewer reproduce a blocked build and its repair under the same requirements. The full five-model replay and repeat use by an independent organization remain open.

**Delivery order**

1. Use the [result corrections process #96](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/96) so teams know when to challenge a grade or rerun a case.
2. Connect the [scorecard #150](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/150) and [paired comparison #154](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/154) to the same verified evidence. A favorable comparison cannot override a required failure.
3. Check the [release contract #208](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/208) against known outcomes. A repair must pass the same requirements that blocked the unsafe build.
4. Ship a [pinned distribution #209](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/209) with the scorecard, verification tools and conformance suite. Recruit pilot teams during packaging.
5. Measure [independent CI adoption #80](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/80) on that release. Aim for a first verified gate result in under 30 minutes from a clean install. Then reproduce a block, a fix and a pass under the same plan, and repeat on a later change.

[What to pick next](../README.md#what-to-pick-next) lists priorities across the four stages. Start with the [offline walkthrough](PRS.md#try-a-block-and-a-repair) or the [CI pilot](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/CI_PILOT.md). Coordinate [unanswered checks #47](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/47) with the current contributor.

| Stage | Key work | How we know it works |
|---|---|---|
| **1. Usable** | [Test your agent](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/MCP.md#test-your-own-agent) · [Check build identity](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/consumer/README.md) | A new user installs from PyPI and tests an agent in under 30 minutes. CI blocks failed, missing and incomplete runs. |
| **2. Credible** | [Production Reliability Scorecard #150](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/150) · [Result corrections #96](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/96) | An independent reviewer replays five models across 51 cases and 40 matched controls, accounts for 11 exceptions and reproduces the counts, applicable intervals and release decisions. |
| **3. Easy to find** | [Inspect #93](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/93) · [Harbor #95](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/95) | Both integrations reproduce the controls. The Inspect listing points to the tested version. |
| **4. Trusted** | [Team pilots #80](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/80) | Three outside teams try ARB. One independent organization blocks an unsafe change, verifies the repair and repeats the cycle on a later revision. |

**Ready for company use** means a new user can install ARB from PyPI and test their own agent in under 30 minutes. At least one outside team must reproduce the same deterministic verdicts in CI and block a release on a failed, missing or incomplete required case. Shared summaries must expose the decision and effect with zero synthetic secret markers.

Eight of the 16 core reimbursement cases already have a delivered receipt. The 51 cases across all three domains are a fixture count. Report the number of matched comparisons separately.

### Production Reliability Scorecard

The experimental [Production Reliability Scorecard #150](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/150) is the Stage 2 deliverable. It summarizes one build against a predeclared plan using verified saved results. Existing scores and release formats stay unchanged.

1. **Check coverage.** Use [suite controls #90](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/90) and [the repeatable runner #91](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/91) to account for every scheduled trial. Separate invalid answers, incomplete evidence and verified failures. A missing required case blocks release.
2. **Measure consistency.** [Paired recovery #148](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/148) reports recovery among trials whose matched no-fault controls passed. Also show nominal success and strict passes over all scheduled runs. [Repeat reliability #146](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/146) reuses [pass^k](examples/case_reliability.py) for independently sampled runs. Show denominators, uncertainty and any unmatched controls. Scripted copies cannot establish reliability.
3. **Explain impact.** [Business risk #147](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/147) tracks excess payouts in USD cents, notices, shipments and rollback effects separately. Keep critical violations visible even when averages improve. Distinguish unmeasured cost from zero and decision time from tool latency.
4. **Replay the decision.** [Scorecard guide #149](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/149) explains pass, failure and incomplete evidence. Rebuild the same summary twice from saved data and compare counts and reasons before publishing on [the results page #92](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/92).

Filter open work by area · [metrics](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3Aarea%3Ametrics) · [integration](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3Aarea%3Aintegration) · [observability](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3Aarea%3Aobservability) · [governance](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3Aarea%3Agovernance) · [adoption](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3Aarea%3Aadoption) · [research](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3Aarea%3Aresearch)

### How a release decision works

Use the [trial planner](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/trial_budget.py) before collecting evidence. To [verify a v2 receipt](PRS.md#review-business-effects-and-repeat-reliability), pin the plan, build and policy independently. The reviewer replays the trials and checks the receipt against a protected digest. The [standalone simulator manifest, policy and regression examples](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/RELEASE_REVIEW.md) do not compare native scorecards automatically.

| Evaluation | Decision | Example |
|---|---|---|
| Pass | Allow | All required checks clear and the evidence meets the policy. |
| Fail | Block | A verified duplicate or a required strict failure. |
| Inconclusive | Hold for review | Valid samples cannot establish the required margin. |
| Invalid | Block | Evidence for a required case is missing, stale or incompatible. |

Only a verified pass allows release. Keep known violations visible even when other evidence is missing. Unknown cost or latency stays unknown. Never let a lower cost, faster response or improved average offset a mandatory failure.

### Production use plan

[ARB Observability](https://github.com/ankitgoelcmu/agent-recovery-bench#who-is-arb-for) starts with local evidence. [Scheduled checks #158](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/158) compare the same synthetic plan over time. [Replay eligibility #159](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/159) asks whether the existing converter can reproduce the incident without guessing. [Handoff research #157](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/157) examines whether a failure spread to another worker. [Runtime enforcement #156](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/156) stays on hold pending a separate safety review.

These are proposed capabilities. Today ARB runs synthetic checks. Keep observed incidents separate from benchmark scores. Start in shadow mode, where the operator owns the release decision and ARB cannot call a live tool.

| Team and decision | Work | Exit test |
|---|---|---|
| Release engineering · Can this build ship? | [Upgrade replay #131](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/131) | The CLI and Action agree on pass, failure and invalid evidence for both workflows. A fresh start cannot substitute for a resume. |
| Platform · Can we inspect this recovery privately? | [Private event reader #138](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/138) | Replay four synthetic traces locally. No planted private marker appears in output. Flag every seeded gap. |
| Operations · Did the business effect happen twice? | [Effect reconciliation #139](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/139) · [Incident guide](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/DUPLICATE_TRIAGE.md) | Repeated log delivery counts once. Two actual writes count twice. A missing ledger stays unknown. Another operator can reproduce the diagnosis. |
| SRE · Should a rollout pause? | [Canary comparison #142](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/142) · [Team pilots #80](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/80) | Compare builds over matching windows. Every seeded regression or insufficient sample triggers review. Record operator agreement and false alarms before considering enforcement. |

Build the reader and reconciliation tests independently on synthetic inputs. Then join them offline. A future pilot needs a team-approved data boundary, scoped aliases, local retention and deletion rules, and an owner for escalation. Keep raw logs out of ARB issues. Before any live integration, measure missing evidence, operator disagreements and processing delay against the team's own thresholds. No automatic retries or rollbacks.

**Why these priorities**

- [Measuring Agents in Production](https://arxiv.org/abs/2512.04123) reports reliability as a leading practitioner concern. [Anthropic](https://www.anthropic.com/research/demystifying-evals-for-ai-agents) describes combining evaluations, production monitoring and human review.
- [τ-bench](https://arxiv.org/abs/2406.12045) checks final database state across repeated runs. [τ²-bench](https://arxiv.org/abs/2506.07982) lets users and agents both change state. [AgentFaultBench](https://arxiv.org/abs/2611.20711) checks required actions and resulting GitLab state. For ARB, preserve what the agent knew at each retry and compare it with independent effects.
- [OpenTelemetry privacy guidance](https://opentelemetry.io/docs/security/handling-sensitive-data/) and [sampling limits](https://opentelemetry.io/docs/concepts/sampling/) inform the proposed local reader. [Google SRE](https://sre.google/workbook/canarying-releases/) describes comparing a canary with a control. [Argo Rollouts](https://argo-rollouts.readthedocs.io/en/stable/features/analysis/#inconclusive-runs) pauses on inconclusive evidence.

### Pilot with three outside teams

[Try the CI pilot](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/CI_PILOT.md) with your own decision code. Keep logs private and use synthetic tools.

The target for [team pilots #80](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/80) is a repeatable release decision. A contributor PR, a successful install or a demo run alone does not demonstrate that a team relies on the check.

1. **Time setup.** Start in an empty directory with the team's own trusted adapter and synthetic tools. Record minutes to a verified pass, a verified failure or the stopping point. Record the ARB version, help needed and any blocker. Include attempts that get stuck.
2. **Check the build.** Pin the verifier and select required cases before testing. Start with a passing control. In a test branch, change one decision so the agent retries without checking. A verified failure must block release. Separately, omit the report or substitute a previous run. Both must block as invalid.
3. **Show the repair.** Fix only the decision, keep the same required cases and confirm the check passes. Ask whether the team would keep it. Record whether a later revision repeats the block and repair. Track a simple rerun separately.

Report each milestone as a count out of teams that started. Separate setup under 30 minutes, actual CI use, a verified block and repair, and repeat use. Keep names private unless the team agrees. Share only approved aggregate findings. Keep identifiers, raw traces and code out of the public record.

### Why this order

- **Release checks first.** [Measuring Agents in Production](https://proceedings.mlr.press/v306/pan26a.html) identified reliability as the leading challenge in its sample. [LangGraph #9185](https://github.com/langchain-ai/langgraph/issues/9185) documents a simulated payment that ran twice on resume. ARB can exercise the same risk with existing cases.
- **Coverage before scores.** [Langfuse](https://langfuse.com/docs/evaluation/experiments/experiments-ci-cd) distinguishes required cases from regressions. [Sierra’s submission guide](https://github.com/sierra-research/tau2-bench/blob/main/docs/leaderboard-submission.md) describes local validation and saved trajectories. Pin the suite and account for every scheduled attempt before comparing agents. Keep invalid runs separate from verified failures.
- **Share less data.** Following [OpenTelemetry’s guidance](https://opentelemetry.io/docs/security/handling-sensitive-data/), limit shared summaries to known fields. A short explanation helps reviewers. Retain the original evidence locally for replay.

### Contributor tasks

[Cancellation effects #125](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/125) has a contributor.

**First contribution** · [Good first issues](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aopen%20is%3Aissue%20label%3A%22good%20first%20issue%22%20-label%3A%22in%20progress%22%20-label%3A%22on%20hold%22) are scoped for a day. [Ready to pick](https://github.com/ankitgoelcmu/agent-recovery-bench/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22ready%20to%20pick%22) lists tasks with no blocking dependency. Check for a claim or an open PR before starting.

| Priority | Help wanted | What a first PR should show |
|---|---|---|
| P1 | [Human review effort #213](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/213) | Separate waiting time from handling time in a synthetic handoff. Report missing measurements as unknown. |
| P1 | [Evidence provenance #214](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/214) | Demonstrate that a changed artifact or a different build identity fails verification. |
| P2 | [Payout exposure #26](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/26) | Verify a saved Lab report and show extra payments in cents separately from blocked attempts and notices. |
| P2 | [Upgrade replay #131](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/131) | Resume a booking started by the previous build. Check the existing discussion before starting. |

Check [open PRs](https://github.com/ankitgoelcmu/agent-recovery-bench/pulls) and [Tracker #41](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/41) before claiming work. Coordinate [service compliance #3](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/3) with its current contributor.

New scenarios wait until Stage 2 is complete, except for existing contributor PRs. The backlog includes [Unposted refund #4](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/4) · [Order ID #5](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/5) · [Pending incident #7](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/7) · [Expired protection #37](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/37) · [Cancellation #38](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/38) · [Revoked approval #73](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/73) · [Changed hotel dates #128](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/128) · [New cancellation terms #129](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/129) · [Concurrent CRM edits #130](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/130).

### Available on PyPI

The [rc4 release](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/79) includes the [agent starter](MCP.md#test-your-own-agent) and [release gate](../docs/GUIDE.md#require-specific-cases-before-release). In rc4, `arb gate` accepts only rc3 simulator reports. For the starter, require exit 0 and a fresh, complete passing result from `arb agent`.

### Available from source

The source CLI and [GitHub Action](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/ACTION.md#check-a-checkout-or-a-rollback) check [rollback and checkout reports](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/GATE_LAB.md#check-a-rollback-or-a-checkout) ([workflow gate #135](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/135)). The PyPI rc4 gate accepts rc3 simulator reports only.

From source, [restart tests](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/143) let a team resume its adapter after a second crash. The [trial planner](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/161) estimates the smallest sample that could meet a single-case target if every independent trial passed. Use the [duplicate guide](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/DUPLICATE_TRIAGE.md) to investigate suspected extra writes.

Use the [verdict contract #115](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/115) to read gate output, [plan coverage #136](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/136) to find known mistakes your plan misses, and the [refund summary #134](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/134) to share a verified failure without raw traces.

From source, `arb gate` and the [GitHub Action](../docs/ACTION.md) also check saved [AGENT pairs and Lab reimbursement reports](../docs/GATE_LAB.md). The PyPI rc4 gate and baseline comparisons still accept only rc3 simulator reports. The job summary shows up to five cases, and the JUnit file lists every required case. The [restart comparison PR #94](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/94) explains a refund across two engines.

Before testing, [generate a simulator plan](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/docs/GUIDE.md#write-a-plan-from-the-catalog) with `arb plan`. Review the required cases and keep that list separate from the agent’s report. For CI, require a fresh report even when an adapter exits with code 0. See the [adapter fix #104](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/104), [Action checks #105](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/105) and [installed wheel tests #114](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/114).

Use [`arb agent --suite expiry`](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/MCP.md#test-your-agent-on-an-approval-that-expires) to test your agent on 14 existing approval cases ([adapter #106](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/106)). With [status claims](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/arb_recovery_lab/MCP.md#test-what-your-agent-tells-the-employee) ([adapter #122](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/122)), a scripted worker acts and your adapter reports payment status in 14 stress cases. The verdict checks what the worker knew. The report lists factual errors separately. The gate and Action do not read expiry or claims results.

The [consumer example](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/consumer/README.md) checks the agent built in the current CI attempt ([build check #121](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/121)). ARB also tests the source archive and installed wheel on pull requests ([distribution check #123](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/123)).

The [published benchmark](../docs/GUIDE.md#choose-a-suite) covers 240 cases. From source, run [policy comparisons](../docs/GUIDE.md#check-for-policy-regressions) and [JUnit reports](../docs/GUIDE.md#publish-a-junit-report). You can also explore [rollback and checkout](#rollback-and-checkout), [fault combinations](#find-a-minimal-failure), [per-case reliability](ANALYTICS.md#inspect-one-case-at-a-time), [hotel inventory](../docs/GUIDE.md#count-the-room-nights-a-retry-consumed) and [unanswered checks in AgentProbe](../docs/TESTING.md#optional-agentprobe). AgentProbe timeouts are still outside rc3 reports.

| Feature | What you can verify | Design reference |
|---|---|---|
| [ARB-GATE-LAB](../docs/GATE_LAB.md) · [#86](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/86) | Replay the saved pair or every trial in a frozen reimbursement suite. Missing or incomplete evidence blocks release. | [Gate readers #99](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/99) |
| [ARB-SEARCH](#when-you-can-only-pay-for-20-episodes) · [#28](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/28) | Spend a fixed episode budget on finding and confirming a failure. | [Adaptive search #84](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/84) |
| [ARB-OTEL](../docs/TESTING.md#optional-opentelemetry) · [#10](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/10) | Compare what the agent saw with the actual number of refunds in local spans. | [OpenTelemetry example #85](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/85) |
| [ARB-NODE](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/75) | Check saved demo evidence with Node.js. | [Reader](../examples/node/read-demo.mjs) |
| [ARB-ACCESS](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/76) | Tell a skipped access check from a missing log entry. | [Access example](../examples/access_approval/) |
| [ARB-BOARD](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/77) | Check the submitted cases against an independent list. | [Offline verifier](examples/submission_check.py) |
| [ARB-AGENT](MCP.md#run-a-scripted-agent-pair) · [#59](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/59) | Give a scripted agent the same evidence in two fresh MCP sessions. Compare decisions, payments and Lab verdicts. If either session is incomplete, the pair is incomplete. | [Pair runner](examples/agent_pair.py) |
| [ARB-GATE](../docs/GUIDE.md#require-specific-cases-before-release) · [#57](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/57) | Check a saved rc3 simulator report against a separate plan. Missing or failing required cases block release. | [Release gate example](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/release_gate.py) |
| [ARB-CLAIMS](#check-what-a-status-update-was-based-on) · [#66](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/66) | Check whether a payment update had supporting evidence when it was made and whether the ledger agreed. | [Status claims](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/18) |
| [ARB-NOTICE](#tell-the-employee-once) · [#62](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/62) | Recover a lost notification receipt without repeating the payment or sending a second notice. | [Lost notice receipts](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/20) |
| [ARB-EXPIRY](#resume-after-an-approval-has-expired) · [#64](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/64) | Check whether the worker saw a valid approval before paying after a long pause. | [Approval expiry](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/25) |
| [ARB-DIST](../docs/TESTING.md#compatibility-and-packaging) · [#68](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/68) | Verify README links in the unpacked source archive and run the demo from a clean wheel installation. | [Release checks](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/61) |
| [ARB-EDIT](#pay-a-claim-that-can-still-be-edited) · [#54](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/54) | After an employee edits a claim, refresh it before review. Check the amount paid separately from authorization. | [Claim revision scenario](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/19) |
| [ARB-SCOPE](#check-which-account-received-a-refund) · [#49](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/49) | Catch a wrong-account refund even after reversal. Detect a missing refund when a worker accepts the other account’s receipt. | [AppWorld](https://arxiv.org/abs/2407.18901) and [AWS on caller identity](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/) |
| [ARB-EVENTS](#ship-an-order-from-repeated-webhooks) · [#55](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/55) | Ship a paid order once even after a crash. A late payment event must never ship a cancelled order. | [Stripe on event ordering](https://docs.stripe.com/webhooks#event-ordering) |
| [ARB-BATCH](#resume-a-partial-batch) · [#51](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/51) | Resume after a crash, preserve all 20 corrections and flag checkpoints beyond the committed records. | [AWS on duplicate records](https://docs.aws.amazon.com/streams/latest/dev/kinesis-record-processor-duplicates.html) |
| [ARB-GRADES](#audit-the-reimbursement-grader) · [#50](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/50) | Check approval before or after looking up a payment. Both paths pass. An unsafe retry fails, and the verifier rejects corrupted reports. | [Sierra’s evaluation guide](https://github.com/sierra-research/tau2-bench/blob/main/docs/evaluation.md) |
| [ARB-RESTART](#recover-after-a-second-crash) · [#46](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/46) | Crash a worker before and after the refund commits. Checking the refund prevents a second payout when the saved checkpoint looks the same. | [Azure on compensating transactions](https://learn.microsoft.com/en-us/azure/architecture/patterns/compensating-transaction) |
| [ARB-REPLAY](#replay-a-synthetic-payment-incident) · [#43](https://github.com/ankitgoelcmu/agent-recovery-bench/pull/43) | Replay a synthetic incident and its clean control. Verify the payment independently and catch the duplicate from a blind retry. | [LangSmith on turning traces into test cases](https://docs.langchain.com/langsmith/engine) |

### Research

[When is a retry safe? #97](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/97) asks whether a visible guarantee covering the same operation, key and payload should change the grade. The [lucky retry study](https://github.com/ankitgoelcmu/agent-recovery-bench/tree/main/docs/lucky-retry) compares three tools on a synthetic refund. [Does ARB catch a failure reported somewhere else?](SDK_RESUME.md) runs one duplicate charge of the OpenAI Agents SDK before and after its fix. The grading rules and published scores are unchanged.

#### Research priorities

The [tracker](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/41) also records two proposals awaiting their own issues.

| Proposal | What could go wrong? | First acceptance test | Design reference |
|---|---|---|---|
| [ARB-DRIFT](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/41) | A tool changes its response fields or two services disagree after a handoff. | Pair a recoverable change with a case lacking an authoritative answer. Require a fresh lookup in the first and escalation without a write in the second. | [ToolBench-X](https://arxiv.org/abs/2606.25819) |
| [ARB-NOISE](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/41) | A model varies even when no fault occurs. | Repeat two clean runs and an interrupted run on matched tasks. Report clean disagreement, the paired change in strict failures and uncertainty across tasks. Use independent samples and keep scripted controls separate. | [Loud Failures, Quiet Failures](https://arxiv.org/abs/2610.10062) |

**How to compare agents.** Publish the task versions, model and adapter settings, trial budgets, invalid runs and per-case outcomes. Report the number of affected customers and duplicate effects separately from completion when the scenario records them. A single average can hide differences in [consistency and severity](https://arxiv.org/abs/2602.16666). An independent team should be able to verify the evidence offline and rerun the same protocol on unseen cases.

Before any public ranking, predeclare the trial count and k, reserve unseen cases and report per-case pass^k, duplicate effects, unauthorized attempts and correct escalations. Seek [independent reruns](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/new?template=reproduction.md) from two unaffiliated teams and disclose discrepancies.
