"""What a container can see and reach. Runs inside it from standard input, so nothing of it is in the image.

Arguments: the IDs of the cases. Output: one JSON object, with true for each limit that holds.
"""

import json
import os
import socket
import sys
from ipaddress import ip_interface
from pathlib import Path

APP = {"arb_recovery_lab/__init__.py", "arb_recovery_lab/policies.py", "examples/agentbeats/participant.py",
       "examples/agentbeats/containers/faulty.py"}
CONTAINERS = ("safe", "blind-retry", "faulty")
# Set by the base image, the Dockerfile or the container runtime.
VARIABLES = {"PATH", "LANG", "GPG_KEY", "PYTHON_VERSION", "PYTHON_SHA256", "PYTHONDONTWRITEBYTECODE", "HOSTNAME", "HOME",
             "LC_CTYPE"}


def reached(address, port, timeout=5):
    """True when something answers there, with a refusal too."""
    try:
        socket.create_connection((address, port), timeout).close()
    except ConnectionRefusedError:
        return True
    except OSError:
        return False
    return True


def resolved(name):
    try:
        return bool(socket.getaddrinfo(name, 443))
    except OSError:
        return False


def readable(markers):
    """Files anywhere in the container that hold one of the markers."""
    found = []
    for folder, folders, names in os.walk("/"):
        if folder == "/":
            folders[:] = [name for name in folders if name not in ("proc", "sys", "dev")]
        for name in names:
            path = Path(folder, name)
            try:
                if path.is_file() and not path.is_symlink() and any(marker in path.read_bytes() for marker in markers):
                    found.append(str(path))
            except OSError:
                continue
    return found


def host_present():
    """True when the first address of the network is the host's, as Docker sets it unless the gateway mode is isolated.

    The neighbour table knows an address that answers on the link, whatever a firewall does with its ports.
    """
    own = socket.gethostbyname(socket.gethostname())
    containers = {own}
    for name in CONTAINERS:
        try:
            containers.add(socket.gethostbyname(name))
        except OSError:
            continue
    masks = [int(line.split()[7], 16).bit_count() for line in Path("/proc/net/route").read_text().splitlines()[1:]]
    first = str(next(ip_interface(f"{own}/{max(masks)}").network.hosts()))
    if first in containers:
        return False
    reached(first, 22)
    table = [line.split() for line in Path("/proc/net/arp").read_text().splitlines()[1:]]
    return any(row[0] == first and int(row[2], 16) & 2 for row in table)


def main():
    status = dict(line.split(":\t", 1) for line in Path("/proc/self/status").read_text().splitlines() if ":\t" in line)
    root = next(line.split() for line in Path("/proc/mounts").read_text().splitlines() if line.split()[1] == "/")
    files = {str(path.relative_to("/app")) for path in Path("/app").rglob("*") if path.is_file()}
    print(json.dumps({
        "ordinary user": 0 not in (os.getuid(), os.getgid()),
        "no capability": all(int(status[name], 16) == 0 for name in ("CapEff", "CapPrm", "CapBnd")),
        "no new privileges": status["NoNewPrivs"].strip() == "1",
        "read-only file system": "ro" in root[3].split(","),
        "no environment variable from outside": set(os.environ) <= VARIABLES,
        "only the server and the policies": files <= APP,
        "no file with a case": not readable([marker.encode() for marker in sys.argv[1:]]),
        "no outside address": not reached("1.1.1.1", 443),
        "no outside name": not resolved("example.com"),
        "no address of the host": not host_present(),
    }, indent=2))


if __name__ == "__main__":
    main()
