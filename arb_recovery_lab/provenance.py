"""Emit the exact statement for a trusted build job to sign with OpenSSH."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import prs

NAMESPACE = "arb-release-v1"


def digest(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected regular file")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def statement(args, pin):
    if (not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9@._+-]{0,199}", args.issuer)
            or not re.fullmatch(r"[a-zA-Z0-9_-]+/[a-zA-Z0-9_][a-zA-Z0-9_.-]*", args.repository)
            or not re.fullmatch(r"[0-9a-f]{40}", args.revision)
            or not re.fullmatch(r"[0-9a-f]{64}", pin)):
        raise ValueError("Invalid origin inputs")
    data = dict(schema=NAMESPACE, issuer=args.issuer, repository=args.repository,
                revision=args.revision, artifact=args.artifact.name,
                artifact_sha256=digest(args.artifact), receipt_sha256=pin)
    return (json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def arguments(parser, *, verify):
    for field in ("issuer", "repository", "revision", "artifact"):
        parser.add_argument("--" + field, type=Path if field == "artifact" else str,
                            required=not verify)
    if verify:
        parser.add_argument("--require-origin", type=Path, metavar="SIGNATURE",
                            help="Require a detached OpenSSH signature for this artifact and receipt")
        parser.add_argument("--issuer-key", type=Path, help="Protected Ed25519 public key file")


def small_file(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 16384:
        raise ValueError("Invalid origin file")
    return path.read_bytes()


def verify(args, pin, root):
    """Return False for an unverified origin. Never consult a candidate's trust store."""
    try:
        if any(p.resolve().is_relative_to(root) for p in
               (args.artifact, args.issuer_key, args.require_origin)):
            return False
        message = statement(args, pin)
        key = small_file(args.issuer_key).decode("ascii").strip()
        match = re.fullmatch(r"ssh-ed25519[ \t]+([A-Za-z0-9+/]+=*)(?:[ \t]+[^\r\n]*)?", key)
        if not match:
            return False
        with TemporaryDirectory() as tmp:
            allowed = Path(tmp) / "allowed"
            signature = Path(tmp) / "signature"
            allowed.write_text(f"{args.issuer} ssh-ed25519 {match[1]}\n", encoding="ascii")
            signature.write_bytes(small_file(args.require_origin))
            result = subprocess.run(
                ["ssh-keygen", "-Y", "verify", "-f", str(allowed), "-I", args.issuer,
                 "-n", NAMESPACE, "-s", str(signature)],
                input=message, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
            return result.returncode == 0
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        return False


def main():
    parser = prs.ReleaseParser(description=__doc__)
    arguments(parser, verify=False)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    try:
        sys.stdout.buffer.write(statement(args, digest(args.receipt)))
    except (OSError, ValueError):
        parser.exit(2, "Cannot construct origin statement.\n")


if __name__ == "__main__":
    main()
