"""Prepare or test the base rc5 wheel on Linux CPython 3.12 without a package index."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile

WHEEL = "agent_recovery_bench-1.0.0rc5-py3-none-any.whl"
PIN = "ba33fc9c6ff3fd549230c1c4b73c7516c2ced8e81bc772decb1c5f443743df1a"
PLAN = dict(schema="arb-agent/0.1", suite="retained", agent="my_agent",
            versions=dict(arb="1.0.0rc3", lab="0.1.0", mcp="2025-11-25"),
            model="local-adapter", build_id="demo-1",
            required_cases=["posted-retained-handoff-lost", "absent-retained-handoff-lost"])


def contents(folder):
    path = folder / WHEEL
    if path.is_symlink() or not path.is_file() or path.stat().st_size != 214535:
        raise ValueError("missing or unexpected wheel")
    data = path.read_bytes()
    if sha256(data).hexdigest() != PIN:
        raise ValueError("wheel hash mismatch")
    component = {"type": "library", "name": "agent-recovery-bench", "version": "1.0.0rc5",
                 "purl": "pkg:pypi/agent-recovery-bench@1.0.0rc5",
                 "hashes": [{"alg": "SHA-256", "content": PIN}]}
    bom = dict(bomFormat="CycloneDX", specVersion="1.5", version=1, components=[component])
    return {WHEEL: data, "sbom.json": (json.dumps(bom, indent=2) + "\n").encode(),
            "requirements.txt": f"./{WHEEL} --hash=sha256:{PIN}\n".encode()}


def prepare(source, target):
    files = contents(source)
    target.mkdir(mode=0o700)
    for name, data in files.items():
        (target / name).write_bytes(data)


def check(bundle):
    expected = contents(bundle)
    if {p.name for p in bundle.iterdir()} != set(expected):
        raise ValueError("unexpected bundle contents")
    for name, data in expected.items():
        path = bundle / name
        if path.is_symlink() or not path.is_file() or path.read_bytes() != data:
            raise ValueError("bundle mismatch")
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        for name, data in expected.items():
            (root / name).write_bytes(data)

        def run(*command, code=0):
            result = subprocess.run(command, cwd=root, timeout=120,
                                    env={"PATH": "/usr/bin:/bin", "HOME": work,
                                         "PIP_CONFIG_FILE": "/dev/null", "PIP_NO_INDEX": "1"})
            if result.returncode != code:
                raise ValueError(f"expected exit {code}, observed {result.returncode}")

        run(sys.executable, "-I", "-m", "venv", "env")
        python = root / "env/bin/python"
        arb = root / "env/bin/arb"
        run(python, "-I", "-m", "pip", "install", "--no-index", "--no-cache-dir",
            "--no-deps", "--require-hashes", "-r", "requirements.txt")
        run(python, "-I", "-m", "pip", "check")
        run(arb, "--version")
        run(arb, "capabilities", "--json")
        run(python, "-I", "-m", "arb_recovery_lab.conformance")
        (root / "plan.json").write_text(json.dumps(PLAN))
        gate = [arb, "gate", "--plan", "plan.json", "result.json"]
        run(*gate, code=2)
        run(arb, "agent", "--init", "my_agent.py")
        run(arb, "agent", "--adapter", "my_agent.py", "--build-id", "demo-1",
            "--out", "result.json")
        run(*gate)
        # An old green report cannot establish a pass for a newer build.
        (root / "next.json").write_text(json.dumps(dict(PLAN, build_id="demo-2")))
        run(arb, "gate", "--plan", "next.json", "result.json", code=2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--prepare-from", type=Path, metavar="WHEEL_DIRECTORY")
    args = parser.parse_args()
    try:
        if args.prepare_from:
            prepare(args.prepare_from, args.bundle)
        else:
            check(args.bundle)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(2, f"Offline check stopped: {exc}\n")
