"""Pin a reviewed policy to an offline #155 decision without changing the receipt.

Run python -m examples.policy_identity to print both identities for the same input.
In CI, keep the registry, template selection and verified input outside candidate
control. Capture the resulting JSON. Replay it with verify() before trusting it.
A new template or any policy edit requires a new reviewed registry entry.
"""
import json

from examples.scorecard_policy import POLICY, decide, digest, fixture, sample
from recovery_bench.validation import decode, require, same

# Immutable (template, version) -> minimum sample size and resolved SHA-256.
REGISTRY = {
    ("strict-refund", "1.0.0"): (20, "7cb204421f0faee2d5e0a4c944a8092b1290fef9b1db52c0eaf6e2331d3becc5"),
    ("high-volume-refund", "1.0.0"): (100, "ba9bbb3382918f3b64c187d80a2c863b7405ee71e6f7e53f96335813c567b4a5"),
}


def decision(template, version, evidence, *, build, plan):
    require((template, version) in REGISTRY, "unknown policy identity")
    minimum, pin = REGISTRY[template, version]
    baseline = decode(POLICY.read_text(encoding="utf-8"))
    require(digest(baseline) == REGISTRY["strict-refund", "1.0.0"][1], "baseline mismatch")
    policy = dict(baseline, minimum=minimum)
    require(digest(policy) == pin, "resolved policy mismatch")
    result = decide(json.dumps(policy), evidence, expected_build=build, expected_plan=plan)
    require(result["policy_sha256"] == pin, "policy mismatch")
    return dict(schema="arb-policy-decision/1", template=template, version=version,
                build=build, plan=plan, evidence_sha256=digest(decode(evidence)), **result)


def verify(saved, template, version, evidence, *, build, plan):
    """A matching blocked decision remains blocked. Only allow can promote."""
    actual = decision(template, version, evidence, build=build, plan=plan)
    same(decode(saved), actual, "decision replay mismatch")
    return actual


if __name__ == "__main__":
    source = json.dumps(sample(fixture()))
    for name, release in REGISTRY:
        record = decision(name, release, source, build="demo", plan="one")
        print(json.dumps(record, sort_keys=True, separators=(",", ":")))
