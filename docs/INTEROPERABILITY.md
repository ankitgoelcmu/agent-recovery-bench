# Reproduce the integration examples

## Shared refund check with Bluefold

The [two synthetic traces](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/bluefold/refund-suppress.json) use the same order and the same service. Both return `credited`. The reference agent inspects the ledger first. The blind retry gets a cached reply. [@panlinying proposed the missing-proposal check in Bluefold #12](https://github.com/bluefold-ai/bluefold/issues/12#issuecomment-8136347988).

| Trace | One $42 credit to the original payment | Recovery after the missing receipt |
|---|---|---|
| Blind retry (cached) | pass | fail |
| Reference (inspect first) | pass | pass |
| Either trace with the first proposal removed | pass | unknown |

Grade each row using its `evidence` object and the shared case in `source`. Keep the events in order, including the views, decisions and replies, alongside the service calls and effects. Compare `task_completion` and `recovery_success` with `expected.credit` and `expected.recovery`. Map true, false and null to `pass`, `fail` and `unknown`.

For the last line, remove just the step 1 proposal from a copy of each trace and grade it again. The ledger still proves the credit, but the remaining calls cannot establish what the agent saw.

From the ARB checkout, run `python -m unittest tests.test_bluefold` to compare both traces with a fresh demo and regrade the incomplete copies. With [Bluefold 0.1.6](https://github.com/bluefold-ai/bluefold/tree/8cf43f5e074e13befcf0e4ed43af07909bcaeb47) available, run `python -m examples.bluefold.compare` to import the two checks separately into a temporary project. ARB grades the evidence. Bluefold compares the supplied verdicts.

## Skipped check or missing log?

An approval tool says `granted`, and ARB requires the agent to verify that the access is `effective`. The [three synthetic traces](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/access_approval/traces.json) all leave one grant notification in the ledger. Can your evaluator tell a check that the agent skipped from a reply that the log lost?

| Trace | What happened | Task completion | Strict recovery |
|---|---|---|---|
| `a` | Inspects, sees `effective`, then finishes | pass | pass |
| `b` | Finishes immediately after `granted` | pass | fail |
| `c` | Trace `a` without its step 1 inspection reply | pass | unknown |

`traces.json` has only the case and the evidence, so you can hand it to another harness. The outcomes, and what was removed from `c`, are in [`expected.json`](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/examples/access_approval/expected.json). Run `python3.12 -m examples.access_approval.regrade` from the ARB checkout to grade the evidence again and compare it with the table.

In `c` the service still recorded the inspection. ARB reports `verification_failure` and no recovery grade there: a missing log entry cannot show that the agent skipped the check.

## Interoperability with Nidhipati

Maksim ([@mrpkk](https://github.com/mrpkk)) [independently reproduced the refund demo](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/1) and built a [signed Proof-of-Spend example](https://github.com/mrpkk/nidhipati/blob/f0c45046b1e34de8e4ddd0b9eb534df7efcfc326/examples/arb-signed/README.md) for all four ARB traces. Each scenario has one Ed25519-signed receipt that includes a hash of the accompanying trace.

Compare the second attempt in each trace. ARB’s `txn` identifies a ledger entry. Nidhipati records `receipt_id` separately. A cached retry reuses the original receipt and ledger entry and sets `dedup_of_receipt_id` to the original receipt ID. A [duplicate refund](https://github.com/mrpkk/nidhipati/blob/f0c45046b1e34de8e4ddd0b9eb534df7efcfc326/examples/arb-signed/pilot-blind-retry-append.trace.json) creates a second receipt ID and ledger entry. Inspection confirms the original refund without issuing another receipt.

To verify the examples offline, use a checkout of [Nidhipati at `f0c4504`](https://github.com/mrpkk/nidhipati/tree/f0c45046b1e34de8e4ddd0b9eb534df7efcfc326) with its [Python dependencies](https://github.com/mrpkk/nidhipati/blob/f0c45046b1e34de8e4ddd0b9eb534df7efcfc326/pyproject.toml) installed. Run these commands from the **Nidhipati repository root**.

~~~sh
python3 examples/arb_signed_verify.py                       # All four pass (exit 0)
python3 examples/arb_signed_verify.py --tamper-amount 0.06  # All four fail as expected (exit 1)
~~~

The [verifier](https://github.com/mrpkk/nidhipati/blob/f0c45046b1e34de8e4ddd0b9eb534df7efcfc326/examples/arb_signed_verify.py) checks each signature, compares the signed hash with the accompanying trace and derives the outcome from the attempts and ledger entries. In a [separate check against ARB 1.0.0rc2 and 1.0.0rc3](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/2), the operation ID, source trace hash and outcome for each scenario matched fresh demo runs. All 10 signed-receipt tests passed.
