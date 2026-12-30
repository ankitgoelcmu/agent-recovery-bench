# Security and data flow for the rc5 CI pilot

**Scope** · Installed `agent-recovery-bench==1.0.0rc5`, the local Python starter and two synthetic retained-approval payment cases. No real payments, customer data, model keys or service credentials are needed. A pass covers only the required cases in the reviewed plan.

## What runs and where data goes

| Step | Data and destination |
|---|---|
| Prepare | The operator installs the wheel and dependencies. A package index may see download requests. Record the artifact hash and installed `arb capabilities --json` output locally. Review `plan.json` separately from the candidate. |
| Run | `arb agent --init my_agent.py` writes starter code at the chosen path. The adapter receives a public synthetic view and returns decisions. Local child processes communicate over standard streams. Each case uses a fresh MCP session. |
| Record | `arb agent --adapter my_agent.py --build-id demo-1 --out "$out/result.json"` writes the selected report path. It includes agent and build labels, versions, case IDs, action sequences, payment and notification counts, violations and verdicts. Job logs can contain case summaries, paths and adapter errors. |
| Decide | `arb gate --plan plan.json "$out/result.json"` reads local files and prints its verdict. Require both commands to succeed. Block failed cases (1), invalid or missing evidence (2) and unexpected errors. The CI owner must enforce the rule. |

## Controls for the CI owner

- **Code and credentials.** A Python adapter executes with job privileges and can read inherited secrets, change files or contact services. Review it first. Use a disposable unprivileged runner with synthetic inputs, no secrets, restricted mounts and outbound networking denied. Keep the verifier, plan and workflow outside candidate control.
- **Network and exports.** The starter path requires no remote service and sends no default telemetry. Custom adapters, model providers, CI log forwarding, artifact uploads and optional tracing can change the data flow. Review each destination before enabling it.
- **Access and retention.** Create a fresh private directory with `umask 077` and `out=$(mktemp -d)`. Restrict report and log access to reviewers. Set a retention period in CI. Remove local copies after review and expire uploaded artifacts, caches and logs separately. ARB does not manage their lifetime. Share only approved summaries.
- **Evidence integrity.** A build label can be copied. A checksum alone cannot identify the producer. Bind the run to the reviewed revision and artifact in CI. The [optional signed receipt check](PROVENANCE.md) runs separately from the rc5 gate. It trusts a protected builder and pinned public key. The verifier reads the artifact and signature locally, then removes its temporary public key list and signature copy. Protect retained signatures and receipts like other evidence.

## Offline check

After installation, run the [retained-pair walkthrough](../README.md#require-specific-cases-before-release) with network access denied and a fresh output directory. In the Linux rc5 check, IPv4 and IPv6 socket creation was blocked. Both starter cases and the gate passed. Repeat with your own adapter before approval. This check does not certify third-party code or establish regulatory compliance.

[CI pilot and negative controls](../examples/CI_PILOT.md) · [Offline installation work](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/215) · [Support policy work](https://github.com/ankitgoelcmu/agent-recovery-bench/issues/228)
