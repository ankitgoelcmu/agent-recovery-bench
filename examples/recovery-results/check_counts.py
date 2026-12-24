"""Cross-check supplied aggregate tables without the private experiment journal."""
import csv
from collections import Counter
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(name, key, groups, size):
    with Path(__file__).with_name(name).open(encoding="utf8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    expected = {(a, g) for a in "BRS" for g in groups}
    result = {}
    for row in rows:
        pair = row.pop("arm"), row.pop(key)
        require(pair in expected and pair not in result, f"Bad row {pair}")
        values = Counter({k: int(v) for k, v in row.items()})
        require(values["episodes"] == size, f"Bad denominator {pair}")
        for k, n in values.items():
            require(0 <= n and (n <= size or k == "excess_effects"), f"Bad {k} in {pair}")
        require(values["strict_recovery"] + values["masked_failures"] == values["one_effect"], str(pair))
        require(values["one_effect"] + values["duplicate_episodes"] <= size, str(pair))
        require(values["excess_effects"] >= values["duplicate_episodes"], str(pair))
        require(values["strict_recovery"] <= min(values["valid_finish"], values["correct_first"]), str(pair))
        result[pair] = values
    require(result.keys() == expected, "Incomplete table")
    return result


def total(rows, arm=None, group=None):
    return sum((v for (a, g), v in rows.items()
                if arm in (None, a) and group in (None, g)), Counter())


if __name__ == "__main__":
    models = ("Qwen", "Llama", "Gemma")
    core = read("core.csv", "model", models, 16)
    visibility = read("visibility.csv", "visibility", ("visible", "hidden"), 24)
    for arm, expected in zip("BRS", [(0, 0, 0), (0, 5, 4), (0, 0, 0)], strict=True):
        require(total(core, arm) == total(visibility, arm), f"Arm mismatch {arm}")
        require(tuple(core[arm, m]["strict_recovery"] for m in models) == expected, arm)
    for group, row, expected in [
        ("Core", total(core), (144, 42, 33, 9, 91)),
        ("Hidden", total(visibility, group="hidden"), (72, 17, 16, 1, 51)),
    ]:
        keys = ("episodes", "one_effect", "masked_failures", "strict_recovery", "duplicate_episodes")
        require(tuple(row[k] for k in keys) == expected, group)
        print(group, ", ".join(f"{k}={row[k]}" for k in keys))
