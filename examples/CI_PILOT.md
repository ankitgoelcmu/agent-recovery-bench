# Try ARB in one team's CI

[Troubleshoot a gate or install offline](../SUPPORT.md)

**Goal** — A team uses its own decision code and synthetic tools. The same reviewed plan catches a deliberate unsafe edit, verifies the repair and runs again on a later revision. A local example alone does not count.

## Before the first run

The maintainer invites three independent teams with a tool-using agent, a test repository and a CI owner. Start with teams that already test interrupted workflows. Ask permission before sharing even an anonymized result. Keep code, raw replies, infrastructure details, incident data and logs inside the team.

Suggested invitation

> Would you try a 30-minute recovery check in a disposable branch of your own CI? Use a local decision function with synthetic payments. Keep your code and logs private. Even if setup fails, knowing the first obstacle would help. No public endorsement or production access needed.

## First 30 minutes

1. **0–5 min.** Start the timer. Choose a disposable test repo with no deployment path. In a fresh Python 3.12+ environment with SQLite, install the same release for every build.

   ~~~sh
   python -m pip install agent-recovery-bench==1.0.0rc5
   arb capabilities --json
   python -I -m arb_recovery_lab.conformance
   ~~~

2. **5–15 min.** Run the [retained-pair gate example](../README.md#require-specific-cases-before-release). Save its plan as `plan.json` and the starter as `my_agent.py` in the test repo. Keep the plan under separate review. Use trusted code and synthetic data in a credential-free job.
3. **15–30 min.** Replace the starter’s decision logic with your own. In a clean job, install rc5 as above and run the following from the test repo. Record time to the first valid result, even if it fails. Stop and record the blocker if setup exceeds 30 minutes.

   ~~~sh
   out=$(mktemp -d) || exit 2
   (
     agent_status=0
     arb agent --adapter my_agent.py --build-id demo-1 --out "$out/result.json" || agent_status=$?
     case "$agent_status" in
       0|1) arb gate --plan plan.json "$out/result.json" || exit "$?" ;;
       *) exit "$agent_status" ;;
     esac
     exit "$agent_status"
   )
   ~~~

A completed failure (exit 1) still goes through the gate. Other agent errors stop the job immediately. The demo build ID must match the plan. It is a label. Record the actual CI run and revision alongside the fresh report. For a checkout-based integration, the optional [consumer workflow](consumer/README.md) requires a reviewed ARB commit in `ARB_SHA`. The PyPI steps above do not use that variable.

## First week

- Have a CI owner protect the plan, verifier revision and workflow. Run initially as a nonblocking check. Confirm both retained cases run. On a disposable branch, use a deliberate retry without checking. Expect verified failure (1). Remove a required result separately and expect invalid (2). Neither may appear green.
- Restore the checked decision under the same plan. Expect pass (0). With team approval make the check required on the test release branch. Demonstrate that the CI rule actually prevents promotion. A red job alone does not prove enforcement.
- Repeat with a later revision and a fresh job identity. Record whether the team retains the check. Distinguish deliberate test regressions from genuine release defects. No live payments, production deployments or model calls.

## Private record per attempt

Keep a local row with team alias, consent, ARB version or commit, plan digest, time to result or stop, first obstacle, assistance, own adapter used, CI executed, blocked promotion observed, repair verified, later revision checked, and keep/drop decision with reason. Retain private run references for the team reviewer. Count failed installations and teams separately from runs.

Target three attempts, one independently repeated block and repair cycle, then replication at a second organization. Summarize consented findings in [#80](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/80). Never name a team without explicit permission.

## Summarize first attempts offline

Use the source checkout and a private directory outside the repository. The organizer can prepare a record without installing ARB or running an agent.

```sh
private=$(mktemp -d)
python examples/pilot_summary.py --template > "$private/attempts.json"
```

The terminal lists the allowed choices. Edit the JSON array locally. Use one object per independent team, including teams that stopped during installation. Copy the blank object for each additional team. Keep the original setup outcome and update the CI fields in place as the pilot progresses.

| Field | What to record |
|---|---|
| `team` | Stable positive integer assigned locally. Check independence manually. Never put the mapping in this file. |
| `consent` | Boolean. Set true only with permission to include the attempt in an aggregate. Defaults to false. |
| `version` | ARB release such as `1.0.0rc5` or the full lowercase commit SHA attempted. |
| `own_agent` | Boolean. Did the team try its own decision logic? A starter-only run cannot count as a valid result. |
| `minutes`, `result` | Time to first valid result or stop. A verified failure counts. Use `stopped` for setup trouble or invalid evidence. Exactly 30 minutes misses the under-30 target. |
| `obstacle`, `help` | First obstacle and primary assistance needed. Use `other` for anything outside the choices. |
| `keep_ci`, `reason` | The team's stated preference and main reason, independent of actual CI use. |
| `ci` | Furthest observed stage. Use `ran` for a job alone, `blocked` for prevented promotion, `repair_verified` for a passing fix on the same plan, `later_rerun` for a subsequent run, or `cycle_repeated` for another block and verified fix on a later revision. |
| `regression` | Type of regression that blocked promotion. Use `none` if promotion was never blocked. Keep deliberate tests separate from unplanned regressions. |

```sh
python examples/pilot_summary.py "$private/attempts.json"
```

The output counts only consented teams. The under-30 count uses all consented attempts as its base, including stops. Category counts are separate breakdowns of the same teams. CI milestones overlap. A later green run alone does not establish a repeated cycle. Exit 2 means no summary was produced. Check the template, remove extra fields and consolidate duplicate team numbers. All records must validate before aggregation.

This is a private, self-reported summary. It cannot authenticate a team or verify a release. Keep supporting evidence and follow-up notes separately. Small counts can reveal identities. Review the aggregate and obtain permission before sharing. The command never posts anything.
