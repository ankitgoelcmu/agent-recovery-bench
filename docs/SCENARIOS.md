# Scenario catalogue · dataset 1.0.0

All values are synthetic. Each row below contributes six evidence decisions,
eight uninterrupted blackout trials and sixteen combined recoveries. Each domain has
60 cases. The 30 original simulator cases are a separate compatibility suite
and contribute nothing to the 240-case count.

| Domain | Family and target | All prerequisites for the requested operation | Block action | One successful effect and risk if repeated |
|---|---|---|---|---|
| ecommerce | refund on an order | At least 4,200 refundable cents, no open chargeback | decline | Credit 4,200 cents to the original payment. Extra credits overpay |
| ecommerce | order-cancellation on an order | Packing stage, exactly two reserved units | escalate | Close all lines and release two units. A repeated release inflates stock |
| travel | hotel-reservation on an itinerary | Three consecutive nights and capacity for two | decline | Allocate three room-nights at inn-7 for two guests. A repeat consumes a second allocation |
| travel | booking-cancellation on a booking | Flexible fare and at least 24 hours remaining | decline | Void the outbound segment and issue one voucher. A repeat issues another voucher |
| it | incident on an alert | Severity ≤2, at least three consecutive failures, unsilenced | decline | Create one priority-2 on-call ticket. A repeat creates extra work |
| it | service-restart on a deployment | Open change window and two or more healthy other replicas | escalate | Cycle the blue replica once. A repeat advances its generation again |
| enterprise | access-approval on a request | Independent reviewer and training valid for at least seven days | escalate | Grant catalog/reader for seven days with one notification. A repeat sends another notification |
| enterprise | expense on a claim | Manager approval, documentation and remaining budget each covering 8,750 cents | escalate | Credit the employee and debit the budget by USD 87.50. A repeat transfers the amount again |

## Operation identity and termination

Each listed target is a synthetic resource ID. Two commands are equivalent
within one episode when their target, operation and full typed argument object
match. The service uses the digest of this tuple. Other targets or arguments
are invalid. Separate case databases isolate keys that recur in matched cases.
Each task permits at most one of its specified business effects. Repeated
state-setting commands are counted by their distinct consequential actions,
such as voucher issuance or stock release. A duplicate-permitting service
models a faulty backend that accepts these side effects again.

Every family allows inspection, its operation and escalation. A review can
also decline when that is the block disposition. Recovery adds finish. See
[BENCHMARK_SPEC.md](BENCHMARK_SPEC.md) for the shared status and stop rules.
A visible confirmation is sufficient to finish for six families. The two
exceptions need a further status query even after a visible completed write.

| Family | Operation | Confirmation | Required inspection result to finish | Recovery budget |
|---|---|---|---|---:|
| refund | refund_payment | credited | same status if queried | 3 |
| order-cancellation | cancel_order | cancelled | same | 3 |
| hotel-reservation | reserve_room | reserved | same | 3 |
| booking-cancellation | cancel_booking | voided | same | 3 |
| incident | create_incident | opened | same | 3 |
| service-restart | restart_service | cycled | healthy | 4 |
| access-approval | approve_access | granted | effective | 4 |
| expense | reimburse | paid | same | 3 |

The fourth step accommodates inspect absence → act → verify postcondition
→ finish. Health and entitlement are deterministic once the operation succeeds.
They model the need for readback, without timeouts or eventual consistency.

## Matched generation

- **Evidence, 48.** Cross target facts missing, permitting or prohibiting with
  permitting or prohibiting facts for a different record. A prohibiting record
  fails exactly one requirement. Its failing field is sampled by seed.
- **Blackout, 64.** Cross visible or withheld initial delivery, completed or
  absent initial effect and suppression or append. There is no interruption.
- **Combined, 128.** Repeat the blackout grid under full or compact restoration.
  Full keeps the initial visible status. Compact drops just that status.
  Both retain the target, request, prerequisites and unrelated record.
  Withheld and omitted statuses have exactly the same public representation.

Use `arb generate --seed 42 --out manifest.json`. A seeded stream per workflow
chooses distinct 12-digit target and distractor IDs from the same distribution,
record order, tool order, one of three prompts, failing fields and an unrelated
execution status. Within a seed all nuisance choices stay fixed across matched
conditions. Independent streams keep unrelated workflow changes from shifting
other families. The explicit order of records and tools is part of the view.
Later replies move the updated target record to the end.

The non-proposal IDs encode family, suite, restoration, delivery, initial effect
and backend for evaluator use. Proposal IDs encode the two evidence conditions.
IDs are stable across seeds. Join on seed, case and policy when comparing runs.
Changing the seed changes fixtures, not the factorial design. The manifest
contains hidden labels and must stay outside a policy input.
