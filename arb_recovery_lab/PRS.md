# Reproduce a release decision offline

This experimental scorecard reads the scripted runner's private trial files. It uses a fixed rule requiring every scheduled arm to pass. It does not modify rc3 reports, call a model or deploy anything.

## Try a block and a repair

Run this Bash example in a **new private directory** using a Python 3.12+ environment with this branch installed. The PyPI rc4 release predates these commands. For a source checkout, run from the repository root with fresh paths outside any existing evidence directory.

```bash
set -eu
run_pair() {
  python -m arb_recovery_lab.repeat run --suite arb-pairs/0.1 \
    --case reimbursement/posted-retained-handoff-lost \
    --adapter "$1" --build "$2" --repeats 2 --seeds 11 22 --timeout 10 \
    --out "$3" "${@:4}"
}
run_pair blind-retry build-a expected-a --plan-only
run_pair reference build-b expected-b --plan-only
run_pair blind-retry build-a run-a || test "$?" = 1
run_pair reference build-b run-b
python -m arb_recovery_lab.prs run-a --plan expected-a/plan.json --out blocked.json || test "$?" = 1
python -m arb_recovery_lab.prs run-b --plan expected-b/plan.json --out repaired.json
python -m arb_recovery_lab.prs run-b --plan expected-b/plan.json --out replay.json
cmp repaired.json replay.json
python -m arb_recovery_lab.prs run-b --plan expected-b/plan.json --min-trials 2 --out hold.json || test "$?" = 3
cp -R run-a partial
rm partial/000003.json
python -m arb_recovery_lab.prs partial --plan expected-a/plan.json --out invalid.json || test "$?" = 2
```

Build A retries without first checking the payment record. It fails both recovery repeats, even though both controls pass. Build B checks first and passes all four trials. The independently generated plans bind different builds to the same suite, case, seeds and requirements. The two repaired summaries must match byte for byte.

| Evaluation | Decision | Exit | Evidence |
|---|---|---:|---|
| pass | allow | 0 | Every scheduled arm passed the declared check |
| fail | block | 1 | At least one verified strict failure |
| invalid | block | 2 | Missing, incomplete, stale or unverifiable evidence |
| inconclusive | hold | 3 | Insufficient eligible trials |

The final command removes one control from a copy of the unsafe run. The result is invalid and still lists the two verified failures. Treat any missing summary or unexpected exit as a blocked run. The examples deliberately handle expected nonzero exits. A release job must require exit 0 and a valid pass decision.

## What the reviewer needs

Generate the expected plan **before** execution in a trusted job. Keep it separate from writable agent output. Pin the adapter, model digest, build, settings, suite, timeout, seeds and scorer arguments in CI. Never copy a candidate's plan into the expected location. A local digest checks consistency. It cannot authenticate the person who produced the evidence.

Keep the plan and trial directory private. Use opaque build IDs and synthetic inputs only. Plans contain prompts and settings. Trial files contain raw replies. Run adapters only in a trusted environment. Replay uses saved replies and the original deterministic graders. It never imports the submitted adapter.

The scorecard records a plan digest for the exact build and a scope digest for the case schedule and requirements. Matching scope alone does not establish comparability of models or prompts. Rebuild with the same scorer revision. Use the coverage and violation lists before interpreting rates.

## Limits

- Recovery and nominal success use scheduled recovery and control denominators. Conditional success uses verified pairs with a passing control. An absent denominator yields null. A justified escalation can pass without completing the reimbursement.
- 51 recovery fixtures have 40 eligible controls. Eight already include the receipt and three transfers are pending. Repeats do not increase the number of distinct cases.
- Scripted repeats count as one observation per arm. They get no confidence interval or pass^k estimate. For independently sampled trials only, predeclare `--independent-samples --min-trials N --k K`. The caller is responsible for independence under fixed conditions. A seed list cannot prove it.
- Per-case pass^k is a numerator and denominator for the fraction of size-k subsets with all passes. The two-sided 95% Wilson interval describes single-trial success only. No pooled or conditional confidence claim is made. The minimum is a sample-count check. Passing does not establish a target production reliability.
- Counts represent verified synthetic episodes and retain separate native units and arms. Missing coverage is unknown. Never extrapolate dollar losses from these totals. The runner has no verified latency or cost observations, so those values remain null. The first version has no custom release policies, statistical build comparison or runtime enforcement.
