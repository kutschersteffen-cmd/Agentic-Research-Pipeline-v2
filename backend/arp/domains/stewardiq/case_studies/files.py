"""The files of a case study (spec engagement-case-studies, slice 2): one page per case study as PowerPoint, Word or PDF, and a
collection of up to 50. The page is a `ReportContent` of fast-rfp-and-reports; the writers and the release check are
`arp.reporting.standard.one_page_*`. Nothing is sent that the check does not pass: a figure that is not in the data, a page that
does not fit, a name in an anonymous file or a company that is restricted now is a refusal, never a file."""

from __future__ import annotations

import re
from dataclasses import asdict
from datetime import date
from typing import TYPE_CHECKING

from arp.domains.stewardiq.case_studies import document
from arp.domains.stewardiq.case_studies.content import Inputs, build, names_in
from arp.domains.stewardiq.case_studies.store import CaseStudies
from arp.reporting.standard.content import Label, Num, Quoted, ReportContent, Section, Table, said, with_closing

if TYPE_CHECKING:
    from arp.reporting.standard.one_page import Sheet

FORMATS = ("pptx", "docx", "pdf")
MAX_ITEMS = 50
MAX_MISSES = 20
NOT_IN_RECORD = "Not in the record"
DRAFT = "Draft, not released"
SOURCE_LIMIT = 70


class FileRefused(Exception):
    """A request that gets no file: `status`, a `detail` and, for a failed check, its `misses`."""

    def __init__(self, status: int, detail: str, misses: list | None = None) -> None:
        super().__init__(detail)
        self.status, self.detail, self.misses = status, detail, misses or []


def _short(text: str) -> str:
    return text if len(text) <= SOURCE_LIMIT else text[: SOURCE_LIMIT - 1] + "…"


def _lines(text: str, ref: str, part: str) -> tuple:
    lines = [t for t in (text or "").split("\n") if t.strip()] or [NOT_IN_RECORD]
    return tuple(said(Quoted(t, f"{ref} {part}")) if t != NOT_IN_RECORD else said(t) for t in lines)


def _figure(figure: dict, ref: str) -> tuple[Table, tuple]:
    a, b = figure["from"], figure["to"]
    nums = [Num(side["value"], "amount", f"{ref} {name}", side["unit"] or "") for name, side in (("before", a), ("after", b))]
    table = Table(
        ("Year", "Value", "Source"),
        tuple((Label(str(side["year"])), num, Label(_short(side["source"]))) for side, num in zip((a, b), nums, strict=True)),
    )
    if a["value"] == 0:
        return table, (said("Change: n/a"),)
    change = Num((b["value"] - a["value"]) / a["value"] * 100, "pct1", f"{ref} change", of=(nums[0], nums[1]))
    return table, (said("Change: ", change),)


def report_content(content: dict, *, ref: str, as_of: date, draft: bool, title: str | None = None) -> ReportContent:
    """A case study's content (as `build` made it, or as it was released) as one page of text and figures."""
    header = content["header"]
    when = f"{header['status']}, {header['period']}"
    subtitle = " · ".join(t for t in (DRAFT if draft else "", header["theme"], when) if t)
    timeline = Table(
        ("Date", "Entry"), tuple((Label(e["date"]), Quoted(e["text"], f"{ref} timeline")) for e in content["timeline"])
    )
    more = (said(Quoted(content["timeline_more"], f"{ref} timeline")),) if content["timeline_more"] else ()
    figure = _figure(content["figure"], ref) if content["figure"] else (None, ())
    page = ReportContent(
        title or header["company"], subtitle, as_of,
        (
            Section("Reason", _lines(content["reason"], ref, "reason")),
            Section("Goal", _lines(content["goal"], ref, "goal")),
            Section("Next step", _lines(content["next_step"], ref, "next step")),
            Section("Timeline", more, timeline),
            Section("Result", _lines(content["result"], ref, "result")),
            Section("Before and after", figure[1], figure[0]),
        ),
    )  # fmt: skip
    if any(isinstance(c, Num) for r in (figure[0].rows if figure[0] else ()) for c in r):
        return with_closing(page)
    return ReportContent(page.title, page.subtitle, as_of, page.sections, said("Data as of ", Label(as_of.isoformat()), "."))


def _released(doc: dict, anonymous: bool) -> dict | None:
    return doc["released"][document.slot_of(anonymous)]


def _sheet(content: ReportContent) -> Sheet:
    from arp.reporting.standard.one_page import sheet_of

    return sheet_of(content)


def _render(fmt: str, sheets: list, title: str) -> bytes:
    try:
        from arp.reporting.standard import one_page_docx, one_page_pdf, one_page_pptx
    except ImportError as exc:
        raise FileRefused(503, "Case study files need the optional `reporting` extra: pip install 'arp[reporting]'") from exc
    return {"pptx": one_page_pptx, "docx": one_page_docx, "pdf": one_page_pdf}[fmt].render(sheets, title)


def _check(data: bytes, fmt: str, sheets: list, contents: list[ReportContent], anonymous: list[tuple[Inputs, list[int]]]) -> None:
    from arp.reporting.standard.one_page_check import check, pages_of

    if misses := check(data, fmt, sheets, contents):
        raise FileRefused(
            409,
            f"The file was not released: {len(misses)} figures or slots do not match the data.",
            [asdict(m) for m in misses[:MAX_MISSES]],
        )
    if anonymous:  # the company's own pages, the cover and contents, the notes and the document properties
        pages, outside = pages_of(data, fmt)
        for inp, at in anonymous:
            if hits := names_in("\n".join([*(pages[i] for i in at), *outside]), inp):
                raise FileRefused(
                    409,
                    "The anonymous file still names the company.",
                    [{"where": "file", "text": hits[0], "expected": "", "reason": "name"}],
                )


def _open(
    service: CaseStudies, items: list[tuple[str, bool]], *, draft: bool, today: date
) -> list[tuple[Inputs, dict, bool, ReportContent]]:
    """Content of each (issue, anonymous), with the company's current state: restricted refuses, an unreleased slot is a 404 or 409."""
    try:
        sources = service.sources([i for i, _ in items])
    except LookupError as exc:
        raise FileRefused(404, "Unknown engagement") from exc
    out = []
    for issue_id, anonymous in items:
        doc, inp = sources[issue_id]
        if inp.restricted:
            raise FileRefused(409, f"The company of {issue_id} is restricted: no file.")
        slot = _released(doc, anonymous)
        if draft:
            content, as_of = build(inp, doc, anonymous).content, today
        elif slot is None:
            word = "anonymous " if anonymous else ""
            raise FileRefused(404 if len(items) == 1 else 409, f"No {word}version of {issue_id} is released.")
        else:
            content, as_of = slot["content"], date.fromisoformat(slot["at"][:10])
        out.append((inp, doc, anonymous, report_content(content, ref=issue_id, as_of=as_of, draft=draft)))
    return out


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "company"


def case_file(
    service: CaseStudies, company_id: str, issue_id: str, fmt: str, *, anonymous: bool, draft: bool, today: date
) -> tuple[bytes, str]:
    """The file of one case study and its name. Raises FileRefused."""
    ((inp, _, _, content),) = _open(service, [(issue_id, anonymous)], draft=draft, today=today)
    if inp.record.company_id != company_id:
        raise FileRefused(404, "Unknown engagement")
    sheets = [_sheet(content)]
    title = "Case study" if anonymous else f"Case study: {content.title}"
    data = _render(fmt, sheets, title)
    _check(data, fmt, sheets, [content], [(inp, [0])] if anonymous else [])
    return data, f"case-study.{fmt}" if anonymous else f"case-study-{_slug(company_id)}.{fmt}"


def _letters(n: int) -> str:
    """0 is A, 25 is Z, 26 is AA."""
    out = ""
    n += 1
    while n:
        n, rest = divmod(n - 1, 26)
        out = chr(65 + rest) + out
    return out


def collection_file(service: CaseStudies, items: list[tuple[str, bool]], fmt: str, *, today: date) -> tuple[bytes, str]:
    """A cover, a contents page and one page per case study, in the order sent. Raises FileRefused."""
    from arp.reporting.standard.one_page import Sheet

    if not 1 <= len(items) <= MAX_ITEMS:
        raise FileRefused(422, f"A collection holds 1 to {MAX_ITEMS} case studies.")
    if len({i for i, _ in items}) != len(items):
        raise FileRefused(422, "Each case study may be in a collection once.")
    opened = _open(service, items, draft=False, today=today)
    kinds: dict[str, set[bool]] = {}
    for inp, _, anonymous, _ in opened:
        kinds.setdefault(inp.record.company_id, set()).add(anonymous)
    if both := [c for c, k in kinds.items() if len(k) > 1]:
        raise FileRefused(422, f"{both[0]} is in the collection both named and anonymous.")
    letters: dict[str, str] = {}
    contents, sheets, lines = [], [], []
    for n, (inp, _, anonymous, content) in enumerate(opened, 1):
        if anonymous:
            letter = letters.setdefault(inp.record.company_id, f"Company {_letters(len(letters))}")
            header = content.subtitle
            content = ReportContent(letter, f"{content.title} · {header}", content.as_of, content.sections, content.closing)
        contents.append(content)
        sheets.append(_sheet(content))
        lines.append(f"{n}. {content.title} · {content.subtitle}")
    themes = {o[3].subtitle.split(" · ")[0] for o in opened}
    cover = Sheet(
        "cover",
        "Case studies",
        f"Data as of {today.isoformat()}.",
        lines=(f"{len(opened)} case studies", f"{len(themes)} themes"),
    )
    toc = Sheet("contents", "Contents", lines=tuple(lines))
    every = [cover, toc, *sheets]
    data = _render(fmt, every, "Case studies")
    _check(data, fmt, every, contents, [(inp, [0, 1, n + 2]) for n, (inp, _, anonymous, _) in enumerate(opened) if anonymous])
    return data, f"case-studies.{fmt}"
