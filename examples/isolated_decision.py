"""Trusted bridge for an opt-in Docker smoke test on a disposable Linux runner."""
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryFile
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
PROGRAM = """
import json, runpy, sys
agent = runpy.run_path('/agent.py')
print(json.dumps(agent['decide'](json.load(sys.stdin)), allow_nan=False))
"""


def decide(view):
    image = (ROOT / "image.id").read_text().strip()
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
        raise ValueError("expected local image ID")
    adapter = ROOT / "candidate.py"
    if adapter.is_symlink() or not adapter.is_file() or "," in str(adapter):
        raise ValueError("expected one regular Python file")
    name = "arb-" + uuid4().hex
    command = ["docker", "run", "--rm", "--name", name, "--pull=never", "--network=none",
               "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
               "--user=65534:65534", "--pids-limit=16", "--memory=128m", "--cpus=1",
               "--ulimit", "cpu=2:3", "--log-driver=none", "--mount",
               f"type=bind,src={adapter},dst=/agent.py,readonly",
               "-i", image, "python", "-I", "-B", "-c", PROGRAM]
    with TemporaryFile() as stream:
        # A hard file size limit on the Docker client bounds private stdout.
        import resource
        def limit():
            resource.setrlimit(resource.RLIMIT_FSIZE, (4096, 4096))
        try:
            done = subprocess.run(command, input=json.dumps(view).encode(), timeout=6,
                                  stdout=stream, stderr=subprocess.DEVNULL, preexec_fn=limit)
            if done.returncode or stream.tell() >= 4096:
                raise ValueError("adapter failed")
            stream.seek(0)
            action = json.load(stream)
            if type(action) is not str or action not in view["actions"]:
                raise ValueError("invalid action")
            return action
        finally:
            subprocess.run(["docker", "rm", "-f", name], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=4)
