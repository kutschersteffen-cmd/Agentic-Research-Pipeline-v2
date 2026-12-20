#!/usr/bin/env python3
"""Ratchet for a full hidden-test run: fail only on rows that are not known to fail (audit B6-05).

usage: holdout_ratchet.py <known failures file> <shard output>...
       holdout_ratchet.py --selftest

<known failures file> lists one row ID per line (`<spec> AC-n`; `#` starts a comment). Each shard output holds
result lines `<row ID>: pass|fail|skip`. Prints a summary, `new failure: <row>` for each failing row that is not
listed, `listed row no longer fails: <row>` for each listed row that now passes or skips (take it off the list), and
`listed row not run: <row>` for a listed row the run did not report. The skips per spec are counted too.
Exits 1 when there is a new failure, else 0: a listed row may stay red, a new red row may not.
"""

import re
import sys
from collections import Counter

RESULT = re.compile(r"^(\S+ AC-\S+): (pass|fail|skip)$")


def parse_known(text):
    rows = (line.split("#", 1)[0].strip() for line in text.splitlines())
    return {r for r in rows if r}


def check(known, outputs):
    results = {}
    for text in outputs:
        for line in text.splitlines():
            if m := RESULT.match(line.rstrip()):
                results[m.group(1)] = m.group(2)
    failing = {r for r, s in results.items() if s == "fail"}
    new = sorted(failing - known)
    counts = Counter(results.values())
    out = [f"holdout ratchet: {len(failing)} failing, {len(failing & known)} known, {len(new)} new; "
           f"{counts['pass']} pass, {counts['skip']} skip"]
    out += [f"new failure: {r}" for r in new]
    out += [f"listed row no longer fails: {r}" for r in sorted(r for r in known if results.get(r) in ("pass", "skip"))]
    out += [f"listed row not run: {r}" for r in sorted(known - results.keys())]
    skips = Counter(r.rsplit(" AC-", 1)[0] for r, s in results.items() if s == "skip")
    if skips:
        out.append("skips per spec: " + ", ".join(f"{spec} {n}" for spec, n in sorted(skips.items(), key=lambda kv: (-kv[1], kv[0]))))
    return not new, out


def selftest():
    known = parse_known("a AC-1  # bug filed\n\n# note\nb AC-2\nc AC-3\nc AC-9\n")
    assert known == {"a AC-1", "b AC-2", "c AC-3", "c AC-9"}
    shard = "holdout shard: 1/2\na AC-1: fail\nb AC-2: pass\nc AC-3: skip\nd AC-4: pass\nd AC-5: skip\nd AC-6: skip\n"
    ok, out = check(known, [shard])
    assert ok and out == [
        "holdout ratchet: 1 failing, 1 known, 0 new; 2 pass, 3 skip",
        "listed row no longer fails: b AC-2",
        "listed row no longer fails: c AC-3",
        "listed row not run: c AC-9",
        "skips per spec: d 2, c 1",
    ], out
    ok, out = check(known, [shard, "d AC-7: fail\na AC-1: pass\n"])
    assert not ok and out[:2] == ["holdout ratchet: 1 failing, 0 known, 1 new; 3 pass, 3 skip", "new failure: d AC-7"], out
    print("selftest ok")


def main(argv):
    if argv[1:] == ["--selftest"]:
        return selftest()
    known_file, *files = argv[1:]
    with open(known_file) as f:
        known = parse_known(f.read())
    outputs = []
    for name in files:
        with open(name) as f:
            outputs.append(f.read())
    ok, out = check(known, outputs)
    print("\n".join(out))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
