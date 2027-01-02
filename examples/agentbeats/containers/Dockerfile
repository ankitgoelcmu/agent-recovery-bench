# The build context is the repository root. Dockerfile.dockerignore lists what it may hold.
FROM docker.io/library/python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2 AS base
WORKDIR /app
COPY requirements/requirements-agentbeats.txt /tmp/
RUN python -m pip install --no-cache-dir -r /tmp/requirements-agentbeats.txt && rm /tmp/requirements-agentbeats.txt
ENV PYTHONDONTWRITEBYTECODE=1
USER 65534:65534

# The policies and the server. No case, no ledger and no grader.
FROM base AS participant
COPY --chmod=755 arb_recovery_lab/__init__.py arb_recovery_lab/policies.py arb_recovery_lab/
COPY --chmod=755 examples/agentbeats/participant.py examples/agentbeats/
ENTRYPOINT ["python", "-m", "examples.agentbeats.participant"]

FROM participant AS faulty
COPY --chmod=755 examples/agentbeats/containers/faulty.py examples/agentbeats/containers/
ENTRYPOINT ["python", "-m", "examples.agentbeats.containers.faulty"]

FROM base AS evaluator
COPY --chmod=755 recovery_bench recovery_bench
COPY --chmod=755 arb_recovery_lab arb_recovery_lab
COPY --chmod=755 examples/agentbeats/evaluator.py examples/agentbeats/
COPY --chmod=755 examples/agentbeats/containers/evaluate.py examples/agentbeats/containers/
ENTRYPOINT ["python", "-m", "examples.agentbeats.containers.evaluate"]
