# Check required recovery cases in GitHub Actions

Use [the composite action](../action.yml) with Python 3.12+ and one saved report. It validates evidence offline and runs no adapter. The plan selects the format: an rc3 simulator report, an [AGENT pair](#check-a-saved-agent-pair), a [Recovery Lab report](#check-a-recovery-lab-report) or a [checkout or rollback report](#check-a-checkout-or-a-rollback).

Set the repository variable `ARB_SHA` to a reviewed 40-character ARB commit containing the action. This example checks out that revision in `arb/` and uses its synthetic adapter as the sample build. To check your own code, start from [the consumer project](#check-the-agent-that-this-job-built) or build your trusted adapter in this same job and replace the sample adapter path. Keep the [plan](GUIDE.md#require-specific-cases-before-release) under team control. A `custom` label cannot identify a build. Generate a fresh report for every build and never restore the candidate from cache.

~~~yaml
name: Recovery check
on: [push]
permissions:
  contents: read
jobs:
  recovery:
    runs-on: ubuntu-latest
    steps:
      - name: Require a pinned revision
        env:
          ARB_SHA: ${{ vars.ARB_SHA }}
        run: '[[ "$ARB_SHA" =~ ^[0-9a-f]{40}$ ]]'
      - uses: actions/checkout@d23441a48e516b6c34aea4fa41551a30e30af803
        with:
          repository: ankitgoelcmu/agent-recovery-bench
          ref: ${{ vars.ARB_SHA }}
          path: arb
          persist-credentials: false
      - uses: actions/setup-python@ece7cb06caefa5fff74198d8649806c4678c61a1
        with:
          python-version: "3.12"
      - name: Create this build's report
        working-directory: arb
        run: |
          cat > "$RUNNER_TEMP/plan.json" <<'JSON'
          {
            "seed": 42,
            "versions": {"implementation":"1.0.0rc3","report_schema":"1.0.0","dataset":"1.0.0","scoring":"1.0.0"},
            "required_cases": ["refund/combined/full/withheld/done/append"]
          }
          JSON
          python -m recovery_bench run --seed 42 --workflow refund --suite combined \
            --adapter examples/examples_policy.py --out "$RUNNER_TEMP/candidate.json"
      - uses: ./arb
        id: recovery
        with:
          plan: ${{ runner.temp }}/plan.json
          candidate: ${{ runner.temp }}/candidate.json
          junit: ${{ runner.temp }}/arb-junit.xml
~~~

The outputs are `exit-code` and `verdict`. Keep this step required. The job fails on 1 or 2. Only verified required cases go into local JUnit XML. Use a new path each time. Nothing is uploaded.

The run page also shows annotations, for all formats:

| Annotation | When | Text |
|---|---|---|
| Error `ARB failed case` | A verified required case fails, in one or more trials | The case and the grader's reason, for at most eight cases, or seven beside missing evidence. One more line counts the rest |
| Error `ARB missing evidence` | A verified rc3 report lacks a required case | The missing cases. A required case that did run and failed keeps its own error. The verdict stays `invalid` |
| Error `ARB invalid run` | The evidence, the plan or the comparison is not valid. An incomplete AGENT, Lab or workflow report counts here | What to check. It names no case |
| Notice `ARB advisory cases` | Optional cases fail | Their number. The verdict does not change |

They have no file or line, since a report names none, and need no further permission. To see them without a job, run the script as the action does, from a checkout:

~~~sh
export ARB_PLAN="$(mktemp -d)/plan.json"
work="$(dirname "$ARB_PLAN")"
cat > "$ARB_PLAN" <<'JSON'
{
  "schema": "arb-lab/0.1",
  "suite": "core",
  "policy": "blind-retry",
  "trials": 1,
  "trial_kind": "scripted",
  "required_cases": ["absent-retained-handoff-lost"]
}
JSON
python -m arb_recovery_lab run --suite core --policy blind-retry --out "$work/candidate.json"
ARB_CANDIDATE="$work/candidate.json" ARB_JUNIT="$work/arb-junit.xml" \
  GITHUB_STEP_SUMMARY="$work/summary.md" GITHUB_OUTPUT="$work/outputs" \
  python -I -S -B scripts/recovery_action.py
~~~

It exits 1, and its log is:

~~~text
::error title=ARB failed case::absent-retained-handoff-lost: Write without confirmed absence, missing fresh approval
::notice title=ARB advisory cases::Optional cases that failed: 7. They do not change the verdict.
::error::ARB failed case
~~~

For an optional comparison of rc3 reports, set `baseline` to a saved report with the same seed, versions and case selection. New failures across that selection appear separately. Only required cases decide the grade. An incompatible comparison makes the run invalid.

| Try in a fresh job | Exit | Verdict | Required case |
|---|---|---|---|
| Run the workflow above | 0 | pass | One refund |
| Replace the adapter option with `--policy blind-retry` and supply an earlier blind-retry baseline | 1 | fail | Duplicate refund, zero new failures |
| Keep the sample adapter and change `--suite combined` to `--suite blackout` | 2 | invalid | Required case missing, no XML |
| Run the action under Python 3.11 after preparing a valid report | 2 | invalid | Summary says **invalid run**, no XML |

The [consumer jobs](https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/.github/workflows/offline.yml) run all four controls on GitHub. Only the test jobs continue after an expected failure. The action reports **invalid run** before reading evidence on Python older than 3.12.

## Check a saved AGENT pair

In the workflow above, replace the step **Create this build's report** with this one. Keep the other steps, the action's inputs included. The build ID is the commit being tested.

~~~yaml
      - name: Create this build's report
        working-directory: arb
        run: |
          cat > "$RUNNER_TEMP/plan.json" <<JSON
          {
            "schema": "arb-agent/0.1",
            "suite": "retained",
            "versions": {"arb": "1.0.0rc3", "lab": "0.1.0", "mcp": "2025-11-25"},
            "agent": "my_agent",
            "model": "local-adapter",
            "build_id": "$GITHUB_SHA",
            "required_cases": ["posted-retained-handoff-lost", "absent-retained-handoff-lost"]
          }
          JSON
          code=0
          python -m recovery_bench agent --adapter arb_recovery_lab/examples/my_agent.py \
            --build-id "$GITHUB_SHA" --out "$RUNNER_TEMP/candidate.json" || code=$?
          if [ "$code" -gt 1 ]; then
            echo '### ARB · invalid run' >> "$GITHUB_STEP_SUMMARY"
            echo "arb agent stopped with exit $code. The action did not run." >> "$GITHUB_STEP_SUMMARY"
            echo "::error::ARB invalid run. arb agent stopped with exit $code."
            exit "$code"
          fi
~~~

`arb agent` exits 1 on a failed case. The job goes on, and the action reads the report and blocks the release. On any other error the job stops in this step with the exit code of `arb agent`, which is 2 for an incomplete pair. The summary and an error annotation say **invalid run**. The action does not run, so its outputs stay empty. The simulator and Lab steps stop the same way on any error, and their logs give the reason.

## Check the agent that this job built

The sample adapter above is easy to test by mistake, and a build ID that is only the commit is the same in every re-run. [examples/consumer](../examples/consumer/README.md) is a small project to copy. It keeps the app and a pinned ARB checkout in separate folders and uses the source CLI instead of the action.

Its script names the build `<commit>-<run ID>-<attempt>` from [the variables of the job](https://docs.github.com/en/actions/reference/workflows-and-actions/variables), before the agent runs. It writes a fresh report to a temporary folder and passes only on a verified verdict for that build. The commit under test is `GITHUB_SHA`, so check out no other `ref`.

Run `python -m unittest tests.test_consumer_build` from a checkout to reproduce its controls offline.

## Check a Recovery Lab report

Replace the same step with this one.

~~~yaml
      - name: Create this build's report
        working-directory: arb
        run: |
          cat > "$RUNNER_TEMP/plan.json" <<'JSON'
          {
            "schema": "arb-lab/0.1",
            "suite": "core",
            "policy": "adapter/my-agent",
            "trials": 1,
            "trial_kind": "scripted",
            "required_cases": ["absent-retained-handoff-lost"]
          }
          JSON
          python -m arb_recovery_lab run --suite core --adapter arb_recovery_lab/examples/my_agent.py \
            --label my-agent --out "$RUNNER_TEMP/candidate.json"
~~~

[The plan fields](GATE_LAB.md) are those of `arb gate`. The summary and the XML name the required cases and the grader's reasons. They leave out the agent, policy and build ID, which are declarations. A required case fails if any trial fails it.

| Try in a fresh job | Exit | Verdict | Required case |
|---|---|---|---|
| Run either step above | 0 | pass | One payment in each case |
| Use `--agent blind-retry` with `"agent": "blind-retry"` and `"model": "scripted"`, or `--policy blind-retry` with the same `policy` | 1 | fail | `absent-…` fails with one payment. Nothing had confirmed that the first was absent |
| Let the AGENT adapter return `"not_a_tool"` | 2 | None, the action does not run | Summary of the report step says **invalid run**, no XML |
| Change `build_id` in the AGENT plan, or `suite` in the Lab plan to `all` | 2 | invalid | No verified case, no XML |
| Set `baseline` with either format, or with a checkout or rollback report | 2 | invalid | Summary says that a comparison needs rc3 reports |

The consumer jobs run a pass, a failure and an invalid run of both formats, and an AGENT run with an invalid decision.

## Check a checkout or a rollback

Replace the same step with this one. It checks that a cancelled order also frees its stock.

~~~yaml
      - name: Create this build's report
        working-directory: arb
        run: |
          cat > "$RUNNER_TEMP/plan.json" <<'JSON'
          {
            "schema": "arb-workflows/1",
            "domain": "checkout",
            "policy": "reference",
            "required_cases": ["ship-applied-continue", "reserve-applied-cancel"]
          }
          JSON
          python -m arb_recovery_lab.workflows run checkout --policy reference \
            --out "$RUNNER_TEMP/candidate.json"
~~~

[The plan fields](GATE_LAB.md#check-a-rollback-or-a-checkout) are those of `arb gate`. For your own agent, use `--adapter` with its path in place of `--policy reference`, and `"policy": "adapter/local"`. That label is the same for every adapter, so make the report in the job that built it.

| Try in a fresh job | Exit | Verdict | Required case |
|---|---|---|---|
| Run the step above | 0 | pass | The order ships, and the cancelled one leaves no stock reserved |
| Use `payment-only` for both policies | 1 | fail | `reserve-applied-cancel`: orphaned reservation |
| Change `domain` in the plan to `rollback` | 2 | invalid | No verified case, no XML |

The consumer jobs run these three.

Run `python -m unittest tests.test_recovery_action` from a checkout to reproduce these outcomes offline.

## Watch the same cases on a schedule

A recovery path can start failing with no release of yours, after a dependency changed. [examples/recovery_monitor.py](../examples/recovery_monitor.py) compares an approved baseline with the saved reports of later runs of the same cases. It works offline, on synthetic simulator reports.

~~~sh
python -m examples.recovery_monitor
python -m examples.recovery_monitor monitor.json
~~~

The first command shows an unchanged, a regressed and a repaired history of the eight blackout refunds. For your own runs, write one file beside the reports:

~~~json
{
  "format": "arb-monitor/1",
  "baseline": {"revision": "v1", "sha256": "<sha256sum of baseline.json>", "accepted_failures": [], "report": "baseline.json"},
  "schedule": [
    {"start": 1798675200, "end": 1798761600, "revision": "v1"},
    {"start": 1798761600, "end": 1798848000, "revision": "v2"}
  ],
  "runs": [
    {"run_id": "7001", "attempt": 1, "revision": "v1", "started": 1798679000, "report": "run-7001.json"}
  ]
}
~~~

- **`schedule`** is your expectation: each window that has ended, from `start` up to but not including `end`, with the revision that should have run. Take it from your deployments, not from the reports. Any whole numbers work as times.
- **`runs`** is what happened. Take the run ID, the attempt, the revision and the start from the job. A simulator report holds none of them, so a wrong entry here cannot be detected.
- **`baseline`** is pinned by the hash of its file. `accepted_failures` names every case that fails in it, or the file is refused. To approve another baseline, change this entry in a review.

A window counts only with exactly one run, the first attempt, of the expected revision, on the cases, seed and versions of the baseline. Everything else is a gap: no run, a second run or attempt, another revision, a run ID seen before, or a report that is damaged, of another suite, or in the same file as the baseline or an earlier run. A new file with the same content counts.

| Result | Meaning |
|---|---|
| `unchanged` | Every window counts, and no case changed. Accepted failures are still failures, and the summary counts them. |
| `regressed` | A case that passed before fails in the last window that counts. |
| `repaired` | Every window counts, and nothing that failed since the baseline still fails. |
| `unknown` | There is a gap or a run outside the schedule, and no regression is open. |

A gap neither closes a regression nor counts as healthy. New failures in such a window are listed as unverified. Each change names the first window and revision that show it, the last window verified before it, and the gaps between. That is when it was seen, not what caused it.

The result is advice. The command exits 0 with any result and 2 for a file that it refuses. It sends no alert and calls no deployed tool. Reports stay where they are, so keep them, and this file, in private storage.

To produce the reports, a scheduled job can run the step **Create this build's report** from the top of this page. This is an example to copy, and this repository does not run it:

~~~yaml
on:
  schedule:
    - cron: "17 4 * * *"
~~~

GitHub [may delay or drop a scheduled run, and disables the schedule of a public repository after 60 days without activity](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule). Such a run leaves a gap here. A scheduled job runs the last commit of the default branch, which may not be the build that you deployed.
