# Challenge a result or correct a case

A failed recovery can be a correct grade. Start by identifying the first point
where the saved run and the [benchmark rules](BENCHMARK_SPEC.md) disagree.
This guide describes a manual review for the expanded simulator. It does not
add a report field or change a published score.

## Report a discrepancy

Open an issue using the [reproducible feedback template](../.github/ISSUE_TEMPLATE/reproduction.md)
with a synthetic example. Include enough information for someone else to
replay it offline.

- Link the original public result and identify the build or commit. Give the
  package version separately from the report’s full `versions` object.
- Give the command, Python version, OS, install method and exit code. For a
  report, include `manifest_sha256`, seed, engine, selection, policy and exact
  case ID. For a demo, give the demo command and row instead.
- Name the disputed metric, expected value and observed value. Cite the rule.
  Include the smallest synthetic sequence showing the visible status,
  decision, service result and effect count. Keep what the agent could see
  separate from what the evaluator learned later.

Keep the original run unchanged in trusted storage. Omit customer records,
private prompts, tokens, local paths, raw logs and run directories. If the
problem needs private inputs, reduce it to a synthetic example first.
See [limitations](LIMITATIONS.md).

## Review and publish

1. **Flag the claim.** Link the issue beside the published result with
   “Disputed”, the affected case, metric and build. Flag totals and comparisons
   that use it too. Pause decisions that depend on the disputed value. Leave
   the original report intact.
2. **Replay.** A reviewer other than the reporter repeats the example on the
   original build. For a saved simulator report run `arb validate FILE` with
   that build, then check the trace against the written rule. A grader can
   reproduce its own mistake. Record the first disagreement, or say which
   evidence is missing and leave the question open.
3. **Decide scope.** The suite maintainer reviews the evidence and confirms
   the affected cases, version changes and manifest policy before merging a
   correction. If the grade stands, record why in the issue and link that
   decision beside the result.
4. **Publish separately.** For a confirmed error, link the original and
   corrected results in both directions. Give the issue, old and new versions,
   affected IDs, before/after values and replay command. Mark the old claim
   “Superseded” and link the correction in the [changelog](../CHANGELOG.md).
   Identify any results still awaiting replay.

## Which runs need work?

| What changed? | Version and evidence |
|---|---|
| Only prose outside the case or prompt | Correct the text in a linked commit. Keep the suite, grader and scores unchanged. |
| How identical evidence is graded | Change the scoring version when grades can change. Regrade every affected row across policies using preserved, sufficient evidence. Rerun when evidence is missing or cannot be replayed. Rebuild dependent totals, paired comparisons and gate decisions. |
| What a case presents or does, or which cases belong to the suite | Change the dataset version and regenerate the manifest. Rerun affected cases and matched controls with the same plan on both sides of a comparison. Rerun the full selection if the affected set cannot be isolated or the comparison needs a common manifest. |

If both inputs and grading change, apply both rules. Record code changes in
the implementation version and format changes in the report schema as
applicable. The manifest identifies the whole input grid, even for a filtered
report. It cannot establish which scoring logic ran. Never relabel an old
report with a new version or splice rows from incompatible manifests.

## Walk through two examples

**A hidden refund receipt.** In the [refund demo](GUIDE.md#try-the-refund-demo) (`arb demo`),
seed 42, `sim`, case `refund/blackout/live/withheld/done/suppress`, the initial
refund succeeded. The agent sees unknown status. The `blind-retry` policy
requests another refund, receives a cached result and finishes. There is one
ledger effect. Task completion passes, strict recovery fails and
`masked_failure` is true. The reference policy inspects first and passes.
The failure alone calls for no regrade.

Suppose a grader instead returned `recovery_success=true` solely because there
was one effect. Report that hypothetical value alongside the sequence above.
If confirmed, review every row using that rule, including other workflows.
Correct the scoring version and regrade those traces. The unchanged input
grid needs no new cases. Link the replacement summary from the disputed one.

**A fictional typo.** Suppose a guide calls the cached response “cahced”.
Link the page and corrected spelling in a documentation PR. No policy input,
effect or score changed. No regrade or benchmark version change is needed.

## Verify the walkthrough

From a fresh checkout with Python 3.12, run these offline checks.

```sh
python -m unittest tests.test_demo.Compatibility
python -m unittest tests.test_demo.Demo.test_matched_evidence_and_independent_grades
```

The first checks links and version compatibility. The second checks all four
refund rows. Confirm that blind retry fails strict recovery with both one
and two effects, while inspection passes with one effect in both backends.
