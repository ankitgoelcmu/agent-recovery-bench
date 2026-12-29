# Opt-in adapter isolation smoke test

This experimental Linux example tests the boundary around a single, stateless Python decision. The ordinary local adapter executes trusted Python directly. Do not run arbitrary submissions there.

Use a disposable runner with Docker, Bash, GNU timeout and Python 3.12+. Provision a reviewed Python 3.12+ image separately by digest and put its local sha256 image ID in ARB_IMAGE. Check out only trusted ARB source. From the repository root run `bash examples/isolated_smoke.sh`. Expect the starter to pass and missing, malformed and timed-out replies to block. The smoke test never pulls an image.

An example job for a team-controlled ephemeral runner with those tools and the approved image preloaded follows. Keep this under the team's control and trigger only on trusted revisions.

```yaml
permissions:
  contents: read
jobs:
  isolated:
    runs-on: [self-hosted, linux, ephemeral-arb]
    timeout-minutes: 12
    steps:
      - uses: actions/checkout@d23441a48e516b6c34aea4fa41551a30e30af803
        with:
          persist-credentials: false
      - name: Check the boundary with synthetic inputs
        env:
          ARB_IMAGE: ${{ vars.ARB_IMAGE }}
        run: bash examples/isolated_smoke.sh
```

Destroy the runner after one job. No secrets, caches, deployment privileges, registry logins or raw artifact uploads. The runner label is only a routing example. The team must configure isolation and disposal.

The trusted host generates the starter and keeps the plan, sentinel, bridge and verifier outside the container. Each call mounts just one file read-only. Standard input carries one public view. The client bounds stdout, discards stderr and accepts only a listed action. The gate runs as a fresh host process. The smoke test checks absence of host files and external network devices. A fresh container loses all in-memory state.

This does not protect against kernel or container runtime vulnerabilities, malicious host code, forged job metadata or covert channels. Docker access itself is privileged. Do not use shared or persistent runners. The negative controls test blocking, not precise attribution of a failure.
