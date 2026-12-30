# Verify a signed build and review receipt

This opt-in check applies to `arb_recovery_lab.release_review verify` from this source revision. The published rc5 wheel and `arb gate` do not enforce it. The receipt format and scores stay the same.

## Trust boundary

A protected build job signs a statement that identifies the artifact and receipt it produced together. It must check out the stated revision, build the named artifact and review that build. Never sign arbitrary digests submitted by a pull request. Keep signing separate from adapter execution. A reviewer must trust the job, its dedicated Ed25519 key and its isolation. The signature cannot prove that a compromised builder ran the tests honestly.

The reviewer pins the public key and issuer together in protected configuration, along with the exact GitHub owner/repository, lowercase 40-character commit ID and expected artifact name. Source the receipt pin independently from the original job. Keep these inputs, the verification command, Python installation, PATH and OpenSSH outside candidate control. Use immutable files in a private directory outside the run and promote only the verified bytes. Replace the pinned key when rotating or revoking it. There is no online key lookup, timestamp, revocation service or freshness check. Reusing the same inputs permits replay.

## Synthetic example (Bash)

Start in a disposable private workspace after the [receipt walkthrough](../arb_recovery_lab/PRS.md). Use an installed build of this revision or a trusted source checkout. Keep its `args` array and `pin`. These keys, repository and revision are test inputs only.

```bash
set -eu
umask 077
demo=$(mktemp -d)
trap 'rm -rf "$demo"' EXIT
printf 'synthetic candidate\n' > "$demo/candidate.bin"
ssh-keygen -q -t ed25519 -N '' -f "$demo/test-key"
origin=(--issuer ci@example.org --repository example/repo
        --revision aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
        --artifact "$demo/candidate.bin")

# Trusted build job only
python -m arb_recovery_lab.provenance "${origin[@]}" --receipt review.json > "$demo/statement"
ssh-keygen -Y sign -f "$demo/test-key" -n arb-release-v1 "$demo/statement"

# Reviewer uses independently protected inputs and the detached signature
python -m arb_recovery_lab.release_review verify "${args[@]}" --pin "$pin" \
  "${origin[@]}" --issuer-key "$demo/test-key.pub" --require-origin "$demo/statement.sig"
```

The statement is compact, sorted ASCII JSON with a final newline. It includes the schema and OpenSSH namespace `arb-release-v1`, issuer, repository, revision, artifact basename and SHA-256 digests of the artifact and receipt. The reviewer reconstructs it from expected inputs and the replayed receipt. Only the detached signature travels from signer to verifier. ARB invokes local OpenSSH `ssh-keygen -Y verify` with a temporary allowlist containing the exact issuer and public key. No private key is needed for verification.

## Release decision

Require all six origin options in protected CI. An incomplete set is an argument error. Omitting all six preserves ordinary receipt verification without an origin claim.

| Exit | Meaning |
|---|---|
| 0 | Review passed. Origin is authenticated only when required. |
| 1 | Review found a failure. |
| 2 | Invalid evidence, pin, receipt or command. Invalid evidence takes precedence. |
| 3 | Too few trials to approve. |
| 4 | Evidence replayed but origin could not be verified. Check the signature, artifact, key, identity, revision and OpenSSH installation. |

Block every nonzero exit. A valid signature never overrides a failed or inconclusive evaluation. Run `python -m unittest arb_recovery_lab.tests.test_provenance -v` with OpenSSH installed. The tests use temporary keys and synthetic files. A skipped test supplies no verification evidence.
