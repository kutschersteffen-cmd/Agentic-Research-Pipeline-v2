"""Last year's vote on pay from an 8-K, item 5.07 (spec sec-company-data, slice 4). Filers lay the result out in many ways: a table per
proposal, one table for all, or label and number line by line. The filing is read as lines of cells: the text above or beside the
numbers says which proposal they belong to. A result that is not certain is None, never a guess."""

from __future__ import annotations

import re
from collections.abc import Iterator

import lxml.html
from lxml import etree

_BLOCKS = {"p", "div", "table", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "body", "hr", "br", "section"}
_LABEL = re.compile(
    r"^(?:number of |total )?(?:votes? |shares? )?(?:voted |cast |to )*[\"“]?"
    r"(?P<kind>for|(?:in )?favou?r|against|affirmative|negative|abstain(?:ed|ing|s)?|abstentions?|broker[ -]*non[ -]*votes?|withh[eo]ld)[\"”]?"
    r"(?: votes?| shares?)?(?: (?:of )?(?:the )?(?:approval|adoption|proposal))?(?: \(#\))?:?$", re.I)  # fmt: skip
_COUNT = re.compile(r"^(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+)$")  # some state parts of a share
_NO_COUNT = re.compile(r"^(?:[-–—*]+|n/?a|none)$", re.I)
_IGNORED = re.compile(r"^[\s$()%.:|]*$|^\(?\d+(?:\.\d+)?\s*%\)?$|^\d{1,3}\.\d+$|%")  # layout cells and shares in per cent
_SHARE_COLUMN = re.compile(r"^(?:% of|(?:[a-z]+ ){0,5}percent(?:age)?\b)[^:]{0,40}$", re.I)
_ROW_NAME = re.compile(r"^(?:total |number of |common |ordinary )*(?:votes?|shares?|stock|total|results?)(?: cast| voted)?:?$", re.I)
_SAME = {"affi": "for", "favo": "for", "in f": "for", "nega": "agai"}
_NOTE = re.compile(r"\s*(?:\(\s*\d+(?:\.\d+)?\s*%[^)]*\)|\(number of (?:votes|shares)\)|(?<=\D)\(\d\)|(?<=\w)\*+)$", re.I)  # `183,363,585 (96.81%)`, `Abstain (1)`, `625,803*`
_LABELLED = re.compile(r"^([^:\d]+):?\s*(\d{1,3}(?:,\d{3})+|\d+)$")  # `For: 900,000` in one cell
_PAIR = re.compile(
    r"(?P<n>\d{1,3}(?:,\d{3})+)\s+(?:votes? |shares? )?(?:\([\d.]+%\) )?(?:were )?(?:counted as )?(?:voted |voting |cast )*(?:in )?[\"“]?(?P<k>for|against|affirmative|negative|favou?r)\b"
    r'|["“]?\b(?P<k2>for|against)["”]?\s*[:–—-]\s*(?P<n2>\d{1,3}(?:,\d{3})+)', re.I)  # fmt: skip
_FREQUENCY = re.compile(r"frequency|how often|every (?:one|two|three|1|2|3)\b|\b(?:one|two|three|1|2|3) years?\b", re.I)
_PAY = re.compile(r"say[- ]on[- ]pay|executive (?:officers?['’]? )?(?:compensation|pay|remuneration)"
                  r"|(?:compensation|remuneration|pay)\b.{0,80}\b(?:(?:named )?executive|NEOs?\b)", re.I | re.S)  # fmt: skip
_OTHER = re.compile(r"\belect(?:ion|ed)?\b|\bdirectors?\b|ratif|account(?:ing|ants)|auditor|\bplan\b|amend|adjourn|merger|golden parachute"
                    r"|(?:share|stock)holder proposal|swiss|compensation report|maximum (?:aggregate )?compensation", re.I)  # fmt: skip
_A_PROPOSAL = re.compile(r"(?<!this )proposal\b|approv", re.I)
_NOT_THE_PAY_VOTE = re.compile(  # among them the vote on what a merger pays the executives
    r"(?:share|stock)holder proposal|golden parachute|merger|business combination|\b(?:be paid|(?:be|become) payable)\b|non-?executive"
    r"|\bswiss\b|\bstatutory\b|maximum (?:aggregate )?compensation|directors[’']? remuneration|\belect(?:ion)? (?:of )?.{0,40}directors?\b", re.I)  # fmt: skip
_BACK = re.compile(  # says nothing new about the topic
    r"^(?:the|this|such) (?:(?:proposal|matter|resolution|vote)s? (?:was|were|is|has|received|passed)\b|table (?:below|above)|(?:voting )?results?\b)", re.I)
_BULLET = re.compile(r"^(?:\(?\w{1,3}[.)]|[•·*–-])$")  # `(c)`
_NEXT = re.compile(r"^(?:(?:proposal|item|matter)s?\s*)?(?:no\.?\s*|number\s+)?\(?\d{1,2}[a-z]?\s*(?:[.:)–—-]|$)\s*(?=\D|$)", re.I)  # `3. Report on lobbying`, `Proposal 3`
_ADVISORY = re.compile(r"advis|non-?binding|say[- ]on[- ]pay", re.I)


def lines(html: str) -> list[list[str]]:
    """The filing as lines: a table row as its cells, other text as one cell per paragraph."""
    root = lxml.html.fromstring(re.sub(r"^\ufeff?\s*<\?xml[^>]*\?>", "", html).encode(), parser=lxml.html.HTMLParser(encoding="utf-8"))
    out: list[list[str]] = [[""]]
    _walk(root, out)
    cells = ([_clean(c) for c in line] for line in out)
    return [kept for line in cells if (kept := [c for c in line if c])]


def text_of(found: list[list[str]]) -> str:
    return "\n".join(" ".join(line) for line in found)


def _walk(node, out: list[list[str]]) -> None:
    if isinstance(node, etree._Comment | etree._ProcessingInstruction) or node.tag in ("script", "style", "head", "ix:header"):
        return
    if node.tag == "tr" and node.find(".//table") is None:
        out += [[_cell(cell) for cell in node.iterchildren("td", "th")], [""]]
        return
    if node.tag in _BLOCKS or node.tag == "tr":
        out.append([""])
    out[-1][-1] += node.text or ""
    for child in node:
        _walk(child, out)
        out[-1][-1] += child.tail or ""
    if node.tag in _BLOCKS or node.tag == "tr":
        out.append([""])


def _cell(node) -> str:
    """The text of a table cell; `Votes<br/>For` keeps its two words apart."""
    if not isinstance(node.tag, str):
        return ""
    inner = (node.text or "") + "".join(_cell(child) + (child.tail or "") for child in node)
    return f" {inner} " if node.tag in _BLOCKS else inner


def _clean(text: str) -> str:
    return re.sub(r"[\s\xa0\u200b]+", " ", text).strip()


def _topic(text: str) -> str | None:
    """`pay` for the advisory vote on executive pay, `other` for another proposal, None for text that names none."""
    if _FREQUENCY.search(text):
        return "other"
    if _PAY.search(text) and not _NOT_THE_PAY_VOTE.search(text) and (_ADVISORY.search(text) or not re.search(r"\bplan\b", text, re.I)):
        return "pay"
    return "other" if _OTHER.search(text) or (_A_PROPOSAL.search(text) and not _BACK.search(text)) else None


def _kind(cell: str) -> str | None:
    match = _LABEL.match(cell)
    return _SAME.get(kind := match["kind"].lower()[:4], kind) if match else None  # `for`, `agai`, `abst`, `brok`, `with`


def _number(cell: str) -> int | None:
    return int(cell.replace(",", "").split(".")[0]) if _COUNT.match(cell) else None


def _parts(cell: str) -> list[str]:
    """A cell without its share in per cent or footnote sign, and `For: 900,000` as label and number."""
    cell = _NOTE.sub("", cell)
    labelled = _LABELLED.match(cell)
    return [labelled[1], labelled[2]] if labelled and _kind(labelled[1].strip()) else [cell]


class _Tally:
    """The numbers read so far for the proposal the text named last."""

    def __init__(self) -> None:
        self.topic: str | None = None
        self.header: list[str | None] = []  # None: a column that is no kind of vote, such as `Votes Cast`
        self.header_at = 0
        self.lines: list[str] = []
        self.open: dict[str, tuple[str, int]] = {}  # label and number line by line: the number and its line
        self.found: list[tuple[int, int, int | None, str]] = []

    def row(self, cells: list[str]) -> None:
        self.lines.append(" ".join(cells))
        here = len(self.lines) - 1
        cells = [part for c in cells for part in _parts(c)]
        cells = [c for c in cells if not _SHARE_COLUMN.match(c) and (not _IGNORED.search(c) or _topic(c))]
        kinds = [k for c in cells if (k := _kind(c))]
        counts = [c for c in cells if _COUNT.match(c) or _NO_COUNT.match(c)]
        words = " ".join(c for c in cells if not _kind(c) and c not in counts)
        topic = _topic(words) or ("other" if len(words) > 3 and _NEXT.match(words) else None)
        if topic:
            self.topic, self.open = topic, {}
        if kinds and not counts:
            if len(kinds) > 1:
                columns = [_kind(c) for c in cells]
                self.header, self.header_at = columns[next(i for i, k in enumerate(columns) if k) :], here
        elif not kinds and not counts and not topic and len(cells) > 1 and not all(_ROW_NAME.match(c) for c in cells):
            self.header = []  # the header of another kind of table, such as `1 year | 2 years | 3 years`
        elif kinds and len(kinds) == len(counts):
            self._pairs(kinds, counts, here)
        elif counts and (topic or not words or _ROW_NAME.match(words)):
            self._columns(counts, here if words else self.header_at)  # bare numbers are too short a quote

    def _columns(self, counts: list[str], first: int) -> None:
        if self.topic == "pay" and len(counts) == len(self.header):
            self._add({k: c for k, c in zip(self.header, counts, strict=True) if k}, self._quote(first))

    def _pairs(self, kinds: list[str], counts: list[str], here: int) -> None:
        if self.topic != "pay":
            return
        self.open |= {k: (c, here) for k, c in zip(kinds, counts, strict=True)}
        if {"for", "agai"} <= set(self.open):
            self._add({k: c for k, (c, _) in self.open.items()}, self._quote(min(at for _, at in self.open.values())))

    def _quote(self, first: int) -> str:
        """The filing from that line to the one just read, so that the quote stands in it as one piece."""
        return "\n".join(self.lines[first:])

    def _add(self, votes: dict[str, str], quote: str) -> None:
        yes, no = (_number(votes.get(k, "")) for k in ("for", "agai"))
        if yes is not None and no is not None and yes + no:
            self.found.append((yes, no, _number(votes.get("abst", "")), quote))

    def sentence(self, text: str) -> None:
        """`900,000 votes for, 100,000 against` in running text."""
        votes = {_SAME.get(k, k): m["n"] or m["n2"] for m in _PAIR.finditer(text) for k in [(m["k"] or m["k2"]).lower()[:4]]}
        if self.topic == "pay" and len(votes) == 2 and len(_PAIR.findall(text)) == 2:
            self._add(votes, text)


def _item(found: list[list[str]]) -> Iterator[list[str]]:
    """The lines of item 5.07, or all when the filing does not mark it."""
    starts = [i for i, line in enumerate(found) if re.match(r"item\s*5\.07", " ".join(line), re.I)]
    for i, line in enumerate(found[starts[0]:] if starts else found):
        if i and re.match(r"item\s*[1-9]\.\d\d|signatures?$", " ".join(line), re.I) and not re.match(r"item\s*5\.07", " ".join(line), re.I):
            return
        yield line


def say_on_pay_result(html: str) -> dict | None:
    """`for`, `against`, `abstain` (None when not stated), `support_pct` (of the votes for and against) and the `quote`; None when there is
    no vote on pay or two results that differ."""
    tally = _Tally()
    for cells in _item(lines(html)):
        tally.row(cells)
        told = [c for c in cells if not _BULLET.match(c)]
        if len(told) == 1:
            tally.sentence(told[0])
    if len({(yes, no) for yes, no, _, _ in tally.found}) != 1:
        return None
    yes, no, abstain, quote = tally.found[-1]
    return {"for": yes, "against": no, "abstain": abstain, "support_pct": round(yes / (yes + no) * 100, 1), "quote": quote}
