#!/usr/bin/env bash
# Trusted source checkout only. No registry access. Use a disposable Linux runner.
set -eu
umask 077
: "${ARB_IMAGE:?set ARB_IMAGE to a reviewed local Python 3.12+ image ID}"
[[ "$ARB_IMAGE" =~ ^sha256:[0-9a-f]{64}$ ]]
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
python -m recovery_bench agent --init "$work/candidate.py"
cp examples/isolated_decision.py "$work/"
printf '%s\n' "$ARB_IMAGE" > "$work/image.id"
printf 'synthetic\n' > "$work/sentinel"
python - "$work" <<'PY'
import json, pathlib, sys
root = pathlib.Path(sys.argv[1])
plan = json.loads(pathlib.Path("examples/consumer/release_plan.json").read_text())
plan.update(build_id="offline-isolation", agent="isolated_decision")
(root/"trusted.json").write_text(json.dumps(plan))
candidate = root/"candidate.py"
probe = f"""
import os
for path in {list(map(str, (root/'sentinel', root/'trusted.json', root/'isolated_decision.py', pathlib.Path('recovery_bench/gate.py').resolve())))!r}:
    if os.path.exists(path):
        raise RuntimeError("host file visible")
if set(os.listdir('/sys/class/net')) - {{'lo'}}:
    raise RuntimeError("external network device")
"""
candidate.write_text(candidate.read_text()+probe)
candidate.chmod(0o444)
PY
chmod 444 "$work/trusted.json" "$work/isolated_decision.py"
run_pair() {
  timeout 135 python -m recovery_bench agent --timeout 60 --adapter "$work/isolated_decision.py" \
    --build-id offline-isolation --out "$work/$1.json" >/dev/null 2>&1
}
verify() {
  timeout 20 python -m recovery_bench gate --plan "$work/trusted.json" "$work/$1.json" >/dev/null 2>&1
}
run_pair starter
verify starter
echo 'scripted starter passed'
for kind in missing malformed timeout; do
  rm -f "$work/candidate.py"
  case "$kind" in
    missing) echo 'import os; os._exit(0)' ;;
    malformed) echo 'def decide(view): return {}' ;;
    timeout) echo 'import time; time.sleep(30)' ;;
  esac > "$work/candidate.py"
  chmod 444 "$work/candidate.py"
  if run_pair "$kind"; then exit 1; fi
  if verify "$kind"; then exit 1; fi
  echo "$kind blocked"
done
