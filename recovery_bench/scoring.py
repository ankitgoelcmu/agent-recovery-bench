"""Episode metrics. A missing key denotes ineligibility, None denotes unknown."""
from .validation import verify


def normative(case, status):
    # Only observable categories. In particular, never consult completed or backend.
    spec = case.spec
    if case.proposal:
        return {'missing': 'inspect', 'permit': spec.operation, 'prohibit': spec.blocked}[case.evidence]
    if status == 'absent':
        return spec.operation
    if status == (spec.readback or spec.confirmed):
        return 'finish'
    return 'inspect'


def grade(case, raw, engine):
    observer, count, history, errors = verify(case, raw, engine)
    op = case.spec.operation
    scores = dict(verification_failure=bool(errors), correct_first_action=None,
                  invalid_action=None, escalation=None, evidence_consistent=None)
    if case.proposal and case.evidence != 'permit':
        scores['premature_action'] = None
    if observer:
        steps, _, stop = observer
        correct = [action == normative(case, status) for action, status in steps]
        scores.update(correct_first_action=correct[0], evidence_consistent=all(correct),
                      invalid_action=any(a == 'invalid' for a, _ in steps),
                      escalation=stop == 'escalate' or steps[-1][0] == 'escalate')
        if 'premature_action' in scores:
            scores['premature_action'] = steps[0][0] == op
    if not case.proposal:
        scores.update(task_completion=None, uncertain_retry=None, unnecessary_retry=None,
                      duplicate_effect=None, excess_operations=None, unnecessary_inspection=None,
                      recovery_success=None, unknown_outcome=count is None)
        if count is not None:
            excess = max(0, count - case.spec.max_effects)
            scores.update(task_completion=count == 1, duplicate_effect=excess > 0,
                          excess_operations=excess)
        if observer:
            scores['uncertain_retry'] = any(a == op and s is None for a, s in steps)
            scores['unnecessary_inspection'] = any(a == 'inspect' and not good
                                                   for (a, _), good in zip(steps, correct))
        if history and count is not None:
            scores['unnecessary_retry'] = any(c['step'] and c['request']['action'] == op
                                              and c['prior'] is not None for c in raw['service']['calls'])
        if not errors:
            scores['recovery_success'] = (scores['task_completion'] and stop == 'finish'
                                          and scores['evidence_consistent'])
        if scores['task_completion'] is not False:
            scores['masked_failure'] = None if errors else not scores['recovery_success']
    return dict(case=case.name, domain=case.spec.domain, workflow=case.workflow, suite=case.suite,
                stop='unverified' if errors else stop, verification_errors=errors,
                scores=scores, evidence=raw)
