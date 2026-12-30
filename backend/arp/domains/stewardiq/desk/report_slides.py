"""The two sets of slides of the UK Stewardship Code report (spec `uk-stewardship-report`, slice 5): one for the governing body
that approves it, one for clients. Everything on them stands in the report or in the record of its year. Pure functions."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from datetime import date
from typing import Literal

from pydantic import BaseModel

from arp.domains.stewardiq.desk.report_charts import ReportChart
from arp.domains.stewardiq.vote_stats import OwnVotes

Audience = Literal["board", "clients"]
NOTHING = "Nothing recorded."
MOST_LINES = 5
MOST_CHARACTERS = 900  # of the lines of a slide together
BESIDE_A_CHART = 450
_SENTENCE_END = re.compile(r"(?<=[.!?])(?<!\b[A-Z]\.)(?<!\b[MD]r\.)(?<!\bMs\.)(?<!\bMrs\.)(?<!\be\.g\.)\s+(?=[A-Z])")
_RESULTS = {"passed": "Passed.", "not_passed": "Not passed.", "withdrawn": "Withdrawn."}


class SlideFigure(BaseModel):
    name: str
    value: str


class ReportSlide(BaseModel):
    title: str
    lines: list[str] = []
    figures: list[SlideFigure] = []
    charts: list[str] = []  # ids of charts of the report


class ReportSlides(BaseModel):
    slides: list[ReportSlide]


class SlideRecord(BaseModel):
    """What the slides say beside the report itself; frozen with it."""

    votes: OwnVotes = OwnVotes(0, 0, 0, 0, 0)
    not_succeeded: str | None = None


def slides_of(report, record: SlideRecord, audience: Audience) -> list[ReportSlide]:
    """`report` is a `DeskReport` with its `code`."""
    title, *others = _for_board(report, record) if audience == "board" else _for_clients(report, record)
    if audience == "clients":
        return [title, *(s for s in others if _says_something(s))]
    return [title, *(s if _says_something(s) else s.model_copy(update={"lines": [NOTHING]}) for s in others)]


def _says_something(slide: ReportSlide) -> bool:
    return bool(slide.lines or slide.figures or slide.charts)


def _for_board(report, record: SlideRecord) -> list[ReportSlide]:
    figures, votes = report.figures, record.votes
    against = f": {votes.against:,} of {votes.voted:,} items" if votes.voted else ""
    steps = _chart(report, lambda c: c.source == "desk" and c.widget.kind == "steps") if figures.engagements else []
    return [
        ReportSlide(title=report.title, lines=["For approval by the governing body"]),
        ReportSlide(title=f"The year {report.year} in figures", figures=_year(report, votes)),
        _state(report),
        ReportSlide(title="How far engagements with a goal got", charts=steps,
                    figures=[] if steps or not figures.engagements else [SlideFigure(name=step, value=f"{n:,}") for step, n in figures.steps.items()]),
        ReportSlide(title=f"Votes against management{against}", lines=_short(_text(report, "principle_4"), BESIDE_A_CHART) if votes.voted else [],
                    charts=_chart(report, lambda c: c.source == "votes" and c.widget.measure == "against_pct") if votes.voted else []),
        ReportSlide(title="What did not succeed", lines=_short(record.not_succeeded or "")),
        _kept_and_new(report),
        _decision(report),
    ]


def _for_clients(report, record: SlideRecord) -> list[ReportSlide]:
    figures, voted = report.figures, record.votes.voted
    released = [c for c in report.case_studies if c.released]
    return [
        ReportSlide(title=f"Stewardship in {report.year}", lines=["What we did as an investor on behalf of our clients"]),
        ReportSlide(title="Our approach", lines=_short(_text(report, "approach"))),
        ReportSlide(title="Our engagements by theme", lines=_short(_text(report, "principle_3"), BESIDE_A_CHART) if figures.engagements else [],
                    charts=_chart(report, lambda c: c.source == "desk" and c.widget.kind == "by_theme") if figures.engagements else []),
        *(ReportSlide(title=f"Case study: {_cut(c.company, 70)}", lines=_case(c.content)) for c in released),
        ReportSlide(title="How we voted", lines=_short(_text(report, "principle_4"), BESIDE_A_CHART) if voted else [],
                    charts=_chart(report, lambda c: c.source == "votes", last=True) if voted else []),
        ReportSlide(title="Votes that mattered", lines=_first([_key_vote(v) for v in report.code.key_votes]) or _short(_text(report, "key_votes"))),
        ReportSlide(title="Work on market-wide risks", lines=_short("\n".join(filter(None, (_text(report, "principle_2"), _text(report, "initiatives")))))),
        ReportSlide(title="What comes next", lines=_first([f"{c.company}: {_one_line(c.content['next_step'])}" for c in released if c.content["next_step"]])),
    ]


def _year(report, votes: OwnVotes) -> list[SlideFigure]:
    f, said = report.figures, []
    if f.engagements:
        said += [("Companies engaged", f"{f.entities:,}"), ("Engagements", f"{f.engagements:,}"), ("Goals reached", f"{f.goals_reached:,}"), ("Engagements escalated", f"{f.escalated:,}")]
    if votes.voted:
        said += [("Shareholder meetings", f"{votes.meetings:,}"), ("Items voted on", f"{votes.voted:,}"),
                 ("Votes against management", f"{votes.against:,} ({100 * votes.against / votes.voted:.1f}%)"),
                 ("Shareholder proposals supported", f"{votes.supported:,} of {votes.proposals:,}")]
    return [SlideFigure(name=name, value=value) for name, value in said]


def _state(report) -> ReportSlide:
    def points(group) -> int:
        return sum(p.section in (group.key, *group.parts) or (p.section == "case_studies" and group.key == "p3") for p in report.open_points)

    open_by_section = [(g.title, points(g)) for g in report.code.sections]
    waiting = sum(n > 0 for _, n in open_by_section)
    title = f"{_n(waiting, 'section')} of the report {'has' if waiting == 1 else 'have'} open points" if waiting else "Every section of the report is ready"
    return ReportSlide(title=title, figures=[SlideFigure(name=name, value=f"{_n(n, 'point')} open" if n else "Ready") for name, n in open_by_section])


def _kept_and_new(report) -> ReportSlide:
    texts = {s.key: s.text for s in report.sections}
    told = [p for p in report.code.parts if texts[p.key]]
    kept, changed, new = ([p.title for p in told if state(p)] for state in (lambda p: p.kept, lambda p: p.last and not p.kept, lambda p: not p.last))
    said = [f"{name}: {', '.join(titles)}." for name, titles in (("Kept from the last report", kept), ("Changed", changed), ("New", new)) if titles]
    return ReportSlide(title=f"{len(kept)} of {_n(len(told), 'text')} {'is' if len(kept) == 1 else 'are'} kept from the last report" if told else "What is kept and what is new", lines=said)


def _decision(report) -> ReportSlide:
    submit = f"Submit it to the {report.audience} by {_day(date.fromisoformat(report.due))}." if report.due else f"Submit it to the {report.audience}."
    if s := report.code.signature:
        return ReportSlide(title="The report is approved and signed", lines=[f"Approved by {s.body} on {_day(s.approved_on)}.", f"Signed by {s.name}, {s.role}.", submit])
    return ReportSlide(title="Decision needed: approve and sign the report", lines=[
        "Approve the report.", "Name who signs it: the Chair, the Chief Executive or the Chief Investment Officer.", submit])


def _case(content: dict) -> list[str]:
    said = [f"{name}: {_one_line(content[part])}" for part, name in (("reason", "Reason"), ("goal", "Goal"), ("result", "Result"), ("next_step", "Next step")) if content[part]]
    return [_cut(line, MOST_CHARACTERS // 4) for line in said]


def _key_vote(v) -> str:
    against = "Management recommended otherwise." if v.against_management else ""
    said = (f"{v.company}: {_cut(v.item, 90).rstrip('.')}.", f"We voted {v.vote.replace('_', ' ')}.", against, _RESULTS.get(v.result, ""))
    return " ".join(filter(None, said))


def _chart(report, wanted: Callable[[ReportChart], bool], last: bool = False) -> list[str]:
    """The first chart of the report that is wanted, or the last one."""
    found = [c.id for c in report.code.charts if wanted(c)]
    return (found[-1:] if last else found[:1])


def _text(report, key: str) -> str:
    return next(s.text for s in report.sections if s.key == key)


def _short(text: str, room: int = MOST_CHARACTERS) -> list[str]:
    """A text as the lines of a slide: its paragraphs if they fit, else its first sentences."""
    paragraphs = [_one_line(p) for p in text.splitlines() if p.strip()]
    if len(paragraphs) <= MOST_LINES and sum(map(len, paragraphs)) <= room:
        return paragraphs
    return _first([s for p in paragraphs for s in _SENTENCE_END.split(p)], room)


def _first(lines: Iterable[str], room: int = MOST_CHARACTERS) -> list[str]:
    """As many lines as a slide holds, the last of which says that there are more."""
    lines, shown = list(lines), []
    if len(lines) <= MOST_LINES and sum(map(len, lines)) <= room:
        return lines
    for line in lines[: MOST_LINES - 1]:
        if shown and len(line) > room:
            break
        shown.append(_cut(line, room))
        room -= len(shown[-1])
    return [*shown, "The report says more."]


def _cut(text: str, most: int) -> str:
    return text if len(text) <= most else f"{text[:most].rsplit(' ', 1)[0]}…"


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _day(day: date) -> str:
    return f"{day.day} {day:%B %Y}"


def _n(n: int, one: str) -> str:
    return f"{n:,} {one if n == 1 else one + 's'}"
