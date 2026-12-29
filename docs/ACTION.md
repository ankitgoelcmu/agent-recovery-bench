# Check required recovery cases in GitHub Actions

Use [the composite action](../action.yml) with Python 3.12+ and one saved report. It validates evidence offline and runs no adapter. The plan selects the format: an rc3 simulator report, an [AGENT pair](#check-a-saved-agent-pair) or a [Recovery Lab report](#check-a-recovery-lab-report).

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
| Set `baseline` with either format | 2 | invalid | Summary says that a comparison needs rc3 reports |

The consumer jobs run a pass, a failure and an invalid run of both formats, and an AGENT run with an invalid decision.

Run `python -m unittest tests.test_recovery_action` from a checkout to reproduce these outcomes offline.
