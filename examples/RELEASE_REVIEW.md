# Review a release offline

These are three independent examples. The policy and comparison use invented inputs. Neither consumes live scorecards. The manifest example verifies a real simulator report. No example changes the ARB gate or deploys a build.

## Separate policy from grading

Run `python -m examples.scorecard_policy` in a source checkout. Expect allow, block, block and hold. Pin [the policy](strict-policy.json) in trusted source before a run. Compare its canonical JSON SHA-256 with the recorded policy identity. Do not let the candidate supply the policy or claim its own verified outcomes.

In this illustrative summary format, a strict pass means all eligible independent trials passed. The trusted producer checks coverage, trial eligibility and independence before creating a row. Each mandatory row needs at least 20 trials and a two-sided 95% Wilson lower bound of at least 0.95 for single-trial success. Even 20/20 is insufficient. Here allowed loss is measured from perfect success. A historical comparison is separate. These thresholds illustrate one team's choice.

Missing mandatory evidence is invalid. Strict failures and excess effects block regardless of averages. Nonrequired strict outcomes are advisory. Safety limits cover all rows. Costs use US cents and remain unknown if missing. Only a verified pass can allow release.

## Verify a refund report

Use a fresh directory and Python 3.12+ in the repository root. The IDs below are synthetic. A trusted job should capture the actual revision, run, attempt and expected policy independently. Protect the reviewed plan and manifest digest separately from the candidate.

```bash
set -eu
work=$(mktemp -d)
mkdir -m 700 "$work/private"
python -m recovery_bench run --policy reference --workflow refund --suite blackout --out "$work/private/report.json"
python - "$work" <<'PY'
import json, pathlib, sys
root = pathlib.Path(sys.argv[1])
plan = dict(seed=42, versions=dict(implementation="1.0.0rc3", dataset="1.0.0",
            scoring="1.0.0", report_schema="1.0.0"),
            required_cases=["refund/blackout/live/withheld/done/append"])
(root/"plan.json").write_text(json.dumps(plan))
PY
args=(--directory "$work/private" --plan "$work/plan.json" --manifest "$work/manifest.json"
      --revision 1111111111111111111111111111111111111111 --run 42 --attempt 1 --policy reference)
python -m examples.release_manifest create "${args[@]}" > "$work/receipt.json"
pin=$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["sha256"])' "$work/receipt.json")
python -m examples.release_manifest verify "${args[@]}" --pin "$pin"
```

A reviewer needs the trusted pin and job inputs, plus local read access to the private report. Only the short summary is intended for sharing. Exit 0 means verified pass, 1 verified failure and 2 invalid. Check the status before using the receipt. The hash detects substitution after capture. It cannot authenticate the collector or prove which source produced an rc3 report.

## Compare builds

Run `python -m examples.paired_margin`. Expect meets_margin, inconclusive and regression. This helper illustrates the decision boundary using precomputed intervals. The synthetic rows show alignment only. They did not produce those intervals.

Predeclare the case population, paired seeds, controls, confidence, metric, and loss tolerance. For independent cases sampled from a target population, estimate the mean of within-case differences in success rates (candidate minus baseline). Resample whole independent cases with replacement, keeping all paired repetitions and controls together. Use the two corresponding percentile bounds. Do not count correlated repeats as independent cases or infer population guarantees for a fixed fixture grid. Have a reviewer validate the estimator and sample size before marking an interval sufficient.

Supply decimal strings. If either endpoint touches the negative margin, hold. A changed set of passing controls makes a conditional comparison inconclusive. No comparison overrides a release blocker.
