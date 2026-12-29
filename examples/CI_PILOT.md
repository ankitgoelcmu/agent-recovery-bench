# Try ARB in one team's CI

**Goal** — A team uses its own decision code and synthetic tools. The same reviewed plan catches a deliberate unsafe edit, verifies the repair and runs again on a later revision. A local example alone does not count.

## Before the first run

The maintainer invites three independent teams with a tool-using agent, a test repository and a CI owner. Start with teams that already test interrupted workflows. Ask permission before sharing even an anonymized result. Keep code, raw replies, infrastructure details, incident data and logs inside the team.

Suggested invitation

> Would you try a 30-minute recovery check in a disposable branch of your own CI? Use a local decision function with synthetic payments. Keep your code and logs private. Even if setup fails, knowing the first obstacle would help. No public endorsement or production access needed.

## First 30 minutes

1. **0–5 min.** Start the timer. Choose an internal test repo with no deployment path. Pin a reviewed ARB commit supporting AGENT reports, for example `02c4ffd1bfa26ffeac8c61ed7fd91ccec29d3921`. Use Python 3.12+. Confirm the checkout with `python -m recovery_bench capabilities --json`. PyPI rc4 lacks this gate reader.
2. **5–15 min.** Copy [the consumer project](consumer/README.md) into the test repo root. Copy [the workflow](consumer/recovery-check.yml) into its .github/workflows directory. Set the repository variable ARB_SHA to the reviewed commit. Use only trusted code and a disposable, credential-free test environment. The default workflow runs Python directly. It does not isolate an untrusted adapter.
3. **15–30 min.** Replace refunds.py logic with a call to the team's own local decision code. Keep the synthetic service, required cases and independent verifier unchanged. Record time to the first valid result, even if it fails. Stop and record the blocker if setup exceeds 30 minutes.

## First week

- Have a CI owner protect the plan, verifier revision and workflow. Run initially as a nonblocking check. Confirm both retained cases run. On a disposable branch, use a deliberate retry without checking. Expect verified failure (1). Remove a required result separately and expect invalid (2). Neither may appear green.
- Restore the checked decision under the same plan. Expect pass (0). With team approval make the check required on the test release branch. Demonstrate that the CI rule actually prevents promotion. A red job alone does not prove enforcement.
- Repeat with a later revision and a fresh job identity. Record whether the team retains the check. Distinguish deliberate test regressions from genuine release defects. No live payments, production deployments or model calls.

## Private record per attempt

Keep a local row with team alias, consent, ARB commit, plan digest, time to result or stop, first obstacle, assistance, own adapter used, CI executed, blocked promotion observed, repair verified, later revision checked, and keep/drop decision with reason. Retain private run references for the team reviewer. Count failed installations and teams separately from runs.

Target three attempts, one independently repeated block and repair cycle, then replication at a second organization. Summarize consented findings in [#80](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/80). Never name a team without explicit permission.
