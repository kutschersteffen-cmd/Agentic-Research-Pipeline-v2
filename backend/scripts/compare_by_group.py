"""What a change to Argus gains and loses in each group of documents, so that a gain in one group cannot hide a loss in another.

    python scripts/compare_by_group.py <folder> --before <run> --after <run> [--target "Green bonds"]

<folder>/reports.json lists what was read: [{"report", "group", "schema", "key"}]. <folder>/keys/<key>.json has the values
looked up in the report (a list of `CheckedFact`), and <folder>/<run>/<key>.json the rows a run read there.
Reads files only and never calls a model. A report only the new run lacks counts as lost; one the old run lacks is left out and named.

"loses" marks every line, a content or a group, that is down by more than 5 % of its values. The exit code is 1 when the change
should not be taken over: a line loses, or the --target does not clearly gain. A line with few values blocks only when its loss
runs through several reports and is unlikely to be luck; else it is named, like every smaller loss."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from arp.domains.argus.projects.gain import MAX_CHANCE, MIN_COMPANIES, chance_of
from arp.domains.argus.projects.yardstick import CheckedFact, comparable, compare
from arp.presets.registry import PRESETS

GROUPS = ("Annual report", "Pay", "Sustainability", "Transition", "Green bonds")
MIN_VALUES, MIN_REPORTS = 200, 3  # below either a content or a group is too small to block a change
MAX_LOSS = 0.05  # of the values, net


@dataclass(frozen=True)
class Judged:
    """One checked value: whether each run has it with number, unit, year and classification right."""

    group: str
    content: str
    report: str
    page: int | None
    before: bool
    after: bool


@dataclass(frozen=True)
class Score:
    values: int
    reports: int
    before: int
    after: int
    gained: int
    lost: int
    gained_reports: int
    lost_reports: int
    chance: float  # how often luck gives a lead this large, counted in tables: the values of one table fail together
    loss_chance: float  # the same for a loss

    @property
    def small(self) -> bool:
        return self.values < MIN_VALUES or self.reports < MIN_REPORTS

    @property
    def gains(self) -> bool:
        return self.gained > self.lost and self.gained_reports >= MIN_COMPANIES and self.chance <= MAX_CHANCE

    @property
    def loses(self) -> bool:
        return self.lost - self.gained > MAX_LOSS * self.values

    @property
    def blocks(self) -> bool:
        return self.loses and (not self.small or (self.lost_reports >= MIN_COMPANIES and self.loss_chance <= MAX_CHANCE))


def score(values: list[Judged]) -> Score:
    tables: Counter[tuple] = Counter()
    for v in values:
        tables[v.report, v.content, v.page] += v.after - v.before
    up, down = sum(n > 0 for n in tables.values()), sum(n < 0 for n in tables.values())
    gained, lost = [v for v in values if v.after and not v.before], [v for v in values if v.before and not v.after]
    return Score(values=len(values), reports=len({v.report for v in values}), before=sum(v.before for v in values), after=sum(v.after for v in values),
                 gained=len(gained), lost=len(lost), gained_reports=len({v.report for v in gained}), lost_reports=len({v.report for v in lost}),
                 chance=chance_of(up, down), loss_chance=chance_of(down, up))


def judge(entry: dict, facts: list[CheckedFact], before: list[dict], after: list[dict]) -> tuple[list[Judged], Counter]:
    """One report read with one schema: its checked values, and how many values each run has wrong, all and without a person.
    Free texts are not judged."""
    if entry["group"] not in GROUPS:
        raise ValueError(f"{entry['key']}: unknown group {entry['group']}")
    asked = PRESETS[entry["schema"]]().fields
    if unknown := {f.field_id for f in facts} - {f.field_id for f in asked}:
        raise ValueError(f"{entry['key']}: the schema no longer has {', '.join(sorted(unknown))}; correct the key")
    fields = {f.field_id: f for f in asked if comparable(f)}
    wrong, counts = {}, Counter()
    for run, rows in (("before", before), ("after", after)):
        found = compare(list(fields.values()), {entry["report"]: rows}, facts)
        wrong[run] = {f.fact_id for f in found.findings if f.cause != "unsure"}
        counts[run], counts[f"{run}_released"] = found.total.wrong, found.total.sure_wrong
    return [
        Judged(group=entry["group"], content=f"{entry['schema'].removeprefix('sch_').removeprefix('facts_')}: {fields[f.field_id].object_type or 'single fields'}",
               report=entry["report"], page=f.page, before=f.fact_id not in wrong["before"], after=f.fact_id not in wrong["after"])
        for f in facts if f.right and f.field_id in fields
    ], counts


def verdict(contents: dict[str, Score], groups: dict[str, Score], wrong: dict[str, Counter], target: str | None) -> tuple[list[str], list[str]]:
    """Why the change should not be taken over (empty when it should), and the losses that do not block it."""
    against = [f"{target} does not clearly gain"] if target and not (target in groups and groups[target].gains) else []
    look_at = []
    for name, s in (groups | contents).items():
        if s.lost > s.gained:
            (against if s.blocks else look_at).append(f"{name} loses {s.lost - s.gained} of {s.values} values")
    for name, n in wrong.items():
        if (more := n["after_released"] - n["before_released"]) > 0:
            (against if name in groups and not groups[name].small else look_at).append(f"{name} releases {more} more wrong values without a person")
    return against, look_at


def _line(name: str, s: Score) -> str:
    return f"{name:<50}{s.reports:>8}{s.values:>8}{s.before:>8}{s.after:>8}{s.gained:>8}{s.lost:>6}{'  loses' if s.loses else '':<7}{'  small' if s.small else '':<7}"


def _by(values: Iterable[Judged], *names: str) -> dict[tuple, Score]:
    parts = defaultdict(list)
    for v in values:
        parts[tuple(getattr(v, n) for n in names)].append(v)
    return {k: score(p) for k, p in sorted(parts.items())}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("folder", type=Path)
    p.add_argument("--before", required=True)
    p.add_argument("--after", required=True)
    p.add_argument("--target", choices=GROUPS, help="the group the change is made for")
    a = p.parse_args(argv)

    values, wrong, left_out, unread = [], defaultdict(Counter), [], []
    for entry in json.loads((a.folder / "reports.json").read_text()):
        runs = [a.folder / run / f"{entry['key']}.json" for run in (a.before, a.after)]
        if not runs[0].exists():
            left_out.append(entry["key"])
            continue
        if not runs[1].exists():
            unread.append(entry["key"])
        facts = [CheckedFact(**f) for f in json.loads((a.folder / "keys" / f"{entry['key']}.json").read_text())]
        judged, counts = judge(entry, facts, *(json.loads(r.read_text()) if r.exists() else [] for r in runs))
        values += judged
        wrong[entry["group"]] += counts

    groups = {name: s for (name,), s in _by(values, "group").items()}
    print(f"{'':<50}{'reports':>8}{'values':>8}{'before':>8}{'after':>8}{'gained':>8}{'lost':>6}")
    contents = {f"{content} [{group}]": s for (content, group), s in _by(values, "content", "group").items()}
    for name, s in contents.items():
        print(_line(name, s))
    print()
    for name in GROUPS:
        if name not in groups:
            print(f"{name:<50}no checked values")
            continue
        n = wrong[name]
        print(f"{_line(name, groups[name])}  wrong {n['before']} -> {n['after']}, without a person {n['before_released']} -> {n['after_released']}")
    if left_out:
        print(f"\nLeft out, not in {a.before}: {', '.join(left_out)}")
    if unread:
        print(f"\nCounted as lost, not in {a.after}: {', '.join(unread)}")
    against, look_at = verdict(contents, groups, wrong, a.target)
    if look_at:
        print("\nDoes not block, but look at: " + "; ".join(look_at))
    print("\n" + ("Do not take over: " + "; ".join(against) if against else f"{f'Take over: {a.target} gains, ' if a.target else ''}no clear loss"))
    return int(bool(against))


if __name__ == "__main__":
    sys.exit(main())
