"""Checks that the `Backend shard K/N` jobs ran every collected backend test exactly once (spec holdout-faster-runs).

Usage: backend_shards.py <dir> <N> [--weights <file>]. Each subfolder of <dir> is one shard's upload from tests/conftest.py: part.txt
(`K/N`), collected.txt (every collected node id) and ran.txt (the node ids it ran). Prints
`backend tests: <ran> of <collected>`; exits 1 with `backend shards: missing K/N` for each part no shard reported,
`backend tests: duplicate <node id>` for a test run twice, and on any other mismatch. Each shard's seconds.txt
(module, seconds per test phase) gives a `backend shards: K/N <s> s` line; `--weights` writes the seconds per
module as JSON, the format of backend/tests/shard_weights.json. `--selftest` checks fixed cases.
"""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path


def check(shards, n):
    """shards: list of (part, collected ids, ran ids). Returns (message lines, ok)."""
    lines = []
    parts = {part for part, _, _ in shards}
    lines += [f"backend shards: missing {k}/{n}" for k in range(1, n + 1) if f"{k}/{n}" not in parts]
    collected = next((c for _, c, _ in shards), [])
    if any(c != collected for _, c, _ in shards):
        lines.append("backend tests: shards collected different test lists")
    ran = Counter(i for _, _, r in shards for i in r)
    lines += [f"backend tests: duplicate {i}" for i, c in sorted(ran.items()) if c > 1]
    lines.insert(0, f"backend tests: {len(ran)} of {len(collected)}")
    ok = len(lines) == 1 and set(ran) == set(collected)
    if not ok and len(lines) == 1:
        lines.append("backend tests: the tests run are not the collected list")
    return lines, ok


def read(root):
    def ids(path):
        return path.read_text().splitlines() if path.exists() else []

    return [((d / "part.txt").read_text().strip(), ids(d / "collected.txt"), ids(d / "ran.txt"))
            for d in sorted(Path(root).iterdir()) if (d / "part.txt").exists()]


def seconds(root):
    """Returns ({part: seconds}, {module: seconds}) from each shard's seconds.txt."""
    per_part, per_module = {}, defaultdict(float)
    for d in sorted(Path(root).iterdir()):
        f = d / "seconds.txt"
        if not (d / "part.txt").exists() or not f.exists():
            continue
        total = 0.0
        for line in f.read_text().splitlines():
            module, sec = line.rsplit("\t", 1)
            per_module[module] += float(sec)
            total += float(sec)
        per_part[(d / "part.txt").read_text().strip()] = total
    return per_part, dict(per_module)


def selftest():
    c = ["a", "b", "c", "d"]
    cases = [
        ("all ran", [("1/2", c, ["a", "b"]), ("2/2", c, ["c", "d"])], True, "backend tests: 4 of 4"),
        ("missing part", [("1/2", c, ["a", "b"])], False, "backend shards: missing 2/2"),
        ("duplicate", [("1/2", c, ["a", "b", "c"]), ("2/2", c, ["c", "d"])], False, "backend tests: duplicate c"),
        ("one not run", [("1/2", c, ["a", "b"]), ("2/2", c, ["c"])], False, "backend tests: 3 of 4"),
    ]
    bad = 0
    for name, shards, want_ok, want_line in cases:
        lines, ok = check(shards, 2)
        good = ok == want_ok and want_line in lines
        bad += not good
        print(f"{'ok  ' if good else 'FAIL'} {name}: {lines}")
    return 1 if bad else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        sys.exit(selftest())
    lines, ok = check(read(sys.argv[1]), int(sys.argv[2]))
    per_part, per_module = seconds(sys.argv[1])
    lines += [f"backend shards: {p} {s:.0f} s" for p, s in sorted(per_part.items())]
    print("\n".join(lines))
    if sys.argv[3:4] == ["--weights"]:
        Path(sys.argv[4]).write_text(json.dumps({m: round(s, 1) for m, s in sorted(per_module.items())}, indent=0) + "\n")
    sys.exit(0 if ok else 1)
