# Changes

## 1.0.0rc3

- Introduce the benchmark through a lost refund receipt and show how to compare recovery policies in the playground, notebook and CLI.
- Add package search terms and direct links to the online tools. Document how to cite rc3 and the archived rc2 traces separately.
- Retain support for rc2, rc1 and 0.4.1 reports and plans. The dataset, prompts, policies, scoring and report schema are unchanged.

## 1.0.0rc2

- Fix documentation and example links on PyPI. Add a regression test for package description links.
- Add a standalone example for PyPI users and versioned project links.
- Keep 1.0.0rc1 and 0.4.1 plans and reports compatible. Scoring, prompts and scenarios are unchanged.

## 1.0.0rc1

- Add `arb demo` and `arb demo --json` for matched simulated refunds, plus five regression tests.
- Bundle a developer quickstart, policy walkthrough, offline checks, optional restart verification and an aggregate worked example.
- Preserve the 0.4.1 benchmark contract. Dataset, scoring, report schema, prompt and experiment format stay at 1.0.0. New plans use the candidate implementation version. Validation accepts both exact version bundles.

## 0.4.1

- Check pinned response identity and envelope completeness. Stop new reservations after provider failures.

## Earlier versions

- 0.4 added model plans, mock profiles, local providers and response replay.
- 0.3 expanded to the 240-case grid and added independent report checks.
- The original simulator and restart scripts retain their own report formats.
