"""Cuts a parsed document into sections and chunks. Pure: no database, no model download until a chunk is counted.

Owns the section role rule and the chunk rule of spec central-evidence-pipeline (chunker version 1). Storing the
result is `arp/retrieval/index.py`; `chunk_document` (arp/ingestion/parsing.py) is a separate, older cut and unchanged.
"""

from __future__ import annotations

import bisect
import re
from dataclasses import dataclass
from functools import cache
from itertools import accumulate, pairwise

from arp.core.model_registry import entry
from arp.ingestion.outline import OutlineEntry, heading_path, outline, page_at, page_starts
from arp.schemas.common import SourceDocument

CHUNKER_VERSION = "2"
# Chunker versions whose stored MiniLM vector a chunk may reuse when its embedded string has no footnotes (a re-index
# after a bump then embeds only the footnoted chunks). A bump that changes `embedded_string` for a chunk WITHOUT
# footnotes must set this to ().
VECTOR_REUSE_FROM = ("1",)
# company_id of a chat-only document (a Research Desk upload): no cross-company search may return its chunks
CHAT_ONLY_PREFIX = "desk_chat_"
MAX_TOKENS = 128  # of the embedded string, [CLS] and [SEP] included
_SPECIAL_TOKENS = 2  # [CLS] and [SEP]
_PROBE_CHARS = 2000  # text this long that already exceeds MAX_TOKENS tells the size of a longer one without encoding it

_WORDS = r"(?:item|note|part|section|chapter|anhang|abschnitt)"
_ROMAN = r"(?:xx|xix|xviii|xvii|xvi|xv|xiv|xiii|xii|xi|x|ix|viii|vii|vi|v|iv|iii|ii|i)"
# the label only counts when what follows it ends a label: `X-Ray` and `Item 1-Business` keep theirs
_LABEL = re.compile(rf"^(?:{_WORDS}\s*)?(?:\d+(?:\.\d+)*|{_ROMAN})[a-z]?(?=[.:)\s–—]|-(?:\s|$))[.:)\-–—\s]*")
_NOT_LETTERS = re.compile(r"[\W\d_]+")
_SENTENCE_END = re.compile(r"""[.!?]["')\]]*\s+|\n[ \t]*\n\s*""")
_FOOTNOTE_RE = re.compile(r"^\s*(\d+[.)]|[*†‡])\s+(.+)")
_ESRS_REF_RE = re.compile(
    r"(?<!\w)(?:ESRS\s+(E[1-5]|S[1-4]|G1|BP|GOV|SBM|IRO)(?:[-–](\d+))?|"
    r"(E[1-5]|S[1-4]|G1|BP|GOV|SBM|IRO)[-–](\d+)|"
    r"(EU\s+Taxonomy))(?!\w)",
    re.IGNORECASE,
)


def extract_page_footnotes(page_text: str) -> dict[str, str]:
    """Scan the last 10 non-empty lines of a page for numbered/symbol footnotes."""
    tail = page_text[-6000:]  # the last 10 lines are all that is read; no HTML/text document is split per chunk
    non_empty = [ln.strip() for ln in tail.splitlines() if ln.strip()]
    footnotes: dict[str, str] = {}
    for line in non_empty[-10:]:
        m = _FOOTNOTE_RE.match(line)
        if m:
            footnotes[m.group(1)] = line
    return footnotes


def _page_slice(doc: SourceDocument, char_start: int) -> str:
    if not doc.page_breaks:
        return doc.full_text
    idx = max(0, bisect.bisect_right(doc.page_breaks, char_start) - 1)
    start = doc.page_breaks[idx]
    end = doc.page_breaks[idx + 1] if idx + 1 < len(doc.page_breaks) else len(doc.full_text)
    return doc.full_text[start:end]


def footnotes_for_chunk(doc: SourceDocument, chunk_text: str, char_start: int, *, is_table: bool = False) -> list[str]:
    """Return page footnotes bound to a chunk (all page footnotes for tables; marker-referenced ones for prose)."""
    page_fns = extract_page_footnotes(_page_slice(doc, char_start))
    if not page_fns:
        return []
    if is_table:
        return list(page_fns.values())
    return [line for marker, line in page_fns.items() if _cites_marker(chunk_text, marker)]


_SUPERSCRIPTS = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")


def _cites_marker(text: str, marker: str) -> bool:
    """A footnote marker is cited as `(1)`, `[1]`, `1)` or a superscript, never as a digit inside a number or year."""
    if not marker[0].isdigit():
        return marker in text
    n = marker.rstrip(").")
    cited = rf"(?:[(\[]{n}[)\]]|(?<![\w.,/%°-]){n}\)|{n.translate(_SUPERSCRIPTS)})"
    return re.search(cited, text) is not None


def extract_esrs_refs(text: str) -> list[str]:
    """Extract normalized statutory ESRS & EU Taxonomy references in first-appearance order."""
    seen: list[str] = []
    for m in _ESRS_REF_RE.finditer(text):
        if m.group(5):
            tag = "EU Taxonomy"
        else:
            code = (m.group(1) or m.group(3)).upper()
            num = m.group(2) or m.group(4)
            tag = f"ESRS {code}-{num}" if num else f"ESRS {code}"
        if tag not in seen:
            seen.append(tag)
    return seen


def section_role(heading: str) -> str:
    """The heading without its number label, lower-cased, letters only: `Item 7A. Risk` -> `risk`."""
    text = _LABEL.sub("", heading.lower(), count=1)
    return _NOT_LETTERS.sub(" ", text).strip() or "untitled"


@dataclass(frozen=True, slots=True)
class Section:
    ordinal: int
    heading: str
    heading_path: list[str]
    role: str
    level: int
    kind: str  # "text" or "table"
    char_start: int
    char_end: int
    page_start: int
    page_end: int


@dataclass(frozen=True, slots=True)
class Chunk:
    section_ordinal: int
    char_start: int
    char_end: int
    page: int
    token_count: int
    text: str


def sections_of(doc: SourceDocument) -> list[Section]:
    """Text before the first heading is section 0 (role `untitled`); each heading starts a section; each table
    span is its own section inside its heading, splitting the heading's text around it. Whitespace-only pieces are dropped."""
    text, starts = doc.full_text, page_starts(doc)
    entries = outline(doc)
    first = entries[0].char_start if entries else len(text)
    spans = [(OutlineEntry("", 0, 1, 0, first), [])] + [(e, heading_path(doc, e.char_start, entries)) for e in entries]
    found: list[Section] = []
    for head, path in spans:
        tables = sorted((t.char_start, t.char_end) for t in doc.table_spans if head.char_start <= t.char_start < head.char_end)
        cuts = [head.char_start, *(p for t in tables for p in t), head.char_end]
        for i, (start, end) in enumerate(zip(cuts, cuts[1:], strict=False)):  # pieces alternate text, table, text, ...
            if end <= start or not text[start:end].strip():
                continue
            found.append(Section(
                ordinal=len(found), heading=head.title, heading_path=path, role=section_role(head.title), level=head.level,
                kind="table" if i % 2 == 1 and tables else "text", char_start=start, char_end=end,
                page_start=page_at(starts, start), page_end=page_at(starts, end - 1)))
    return found


@cache
def _tokenizer():
    """The MiniLM tokenizer without truncation, so a text's whole token count is known. Tests replace this function."""
    try:
        from huggingface_hub import hf_hub_download
        from tokenizers import Tokenizer
    except ImportError as exc:  # both come with fastembed
        raise RuntimeError("The document index counts tokens with the MiniLM tokenizer: pip install 'arp[embeddings]'.") from exc

    e = entry("embed")
    tok = Tokenizer.from_file(hf_hub_download(e.hf_id, "tokenizer.json", revision=e.revision))
    tok.no_truncation()
    tok.no_padding()
    return tok


def embedded_string(path: list[str], text: str, footnotes: list[str] | None = None) -> str:
    """What the embedding model reads for a chunk: its heading path, a newline, the text, and optional footnotes."""
    base = " > ".join(path) + "\n" + text
    if footnotes:
        return base + "\nFootnotes: " + " ".join(footnotes)
    return base


def chunks_of(doc: SourceDocument, sections: list[Section]) -> list[Chunk]:
    tok = _tokenizer()
    starts = page_starts(doc)
    out: list[Chunk] = []
    for sec in sections:
        for start, end, tokens in _tile(doc.full_text, sec, tok):
            out.append(Chunk(sec.ordinal, start, end, page_at(starts, start), tokens, doc.full_text[start:end]))
    return out


def _tile(text: str, sec: Section, tok) -> list[tuple[int, int, int]]:
    """(start, end, token_count) pieces that tile the section: each ends at a sentence end (table: a line end) and
    holds at most MAX_TOKENS; a single sentence or row above the limit is cut at the token limit.

    The tokenizer splits at whitespace first and every sentence ends in whitespace, so a piece has the tokens of its
    heading path plus those of its sentences: each sentence is encoded once, not again with every one that follows."""
    edges = [sec.char_start, *_boundaries(text, sec)]
    head = len(tok.encode(embedded_string(sec.heading_path, "")).ids)  # [CLS] and [SEP] included
    before = [0, *accumulate(len(tok.encode(text[a:b]).ids) - _SPECIAL_TOKENS for a, b in pairwise(edges))]  # tokens before each edge

    def count(start: int, end: int) -> int:
        if end - start > _PROBE_CHARS and count(start, start + _PROBE_CHARS) > MAX_TOKENS:
            return MAX_TOKENS + 1  # a sentence of 100 kB is not encoded in full to learn that it does not fit
        return len(tok.encode(embedded_string(sec.heading_path, text[start:end])).ids)

    pieces, start = [], sec.char_start
    while start < sec.char_end:
        i = bisect.bisect_right(edges, start)  # edges[i] ends the sentence `start` is in
        whole = edges[i - 1] == start  # False: the rest of a sentence that was cut at the token limit
        tokens = head + before[i] - before[i - 1] if whole else count(start, edges[i])
        if tokens > MAX_TOKENS:
            end = _cut_at_token_limit(text, sec, start, edges, tok)
            tokens = count(start, end)
        else:
            last = bisect.bisect_right(before, before[i] + MAX_TOKENS - tokens) - 1  # the last sentence that still fits
            end, tokens = edges[last], tokens + before[last] - before[i]
        pieces.append((start, end, tokens))
        start = end
    return pieces


def _boundaries(text: str, sec: Section) -> list[int]:
    """Offsets inside the section where a chunk may end. A heading line is never cut inside."""
    span = text[sec.char_start:sec.char_end]
    cuts = [sec.char_start + m.end() for m in (re.finditer(r"\n", span) if sec.kind == "table" else _SENTENCE_END.finditer(span))]
    if sec.kind == "text" and sec.heading and span.startswith("#"):
        heading_end = sec.char_start + span.find("\n") + 1 if "\n" in span else sec.char_end
        cuts = [heading_end, *(c for c in cuts if c > heading_end)]
    return sorted({*cuts, sec.char_end})


def _cut_at_token_limit(text: str, sec: Section, start: int, cuts: list[int], tok) -> int:
    """End of the longest prefix from `start` that fits MAX_TOKENS, at least one character. Encodes a window of the
    over-long sentence or row (grown until it holds the tokens needed), never the rest of the section."""
    sentence_end = cuts[bisect.bisect_right(cuts, start)]
    prefix = embedded_string(sec.heading_path, "")
    window = _PROBE_CHARS
    while True:
        end = min(sentence_end, start + window)
        ends = [o[1] - len(prefix) for o in tok.encode(prefix + text[start:end]).offsets if o != (0, 0)]
        if end == sentence_end or len(ends) >= MAX_TOKENS:  # the last token of a cut-off window may be partial
            break
        window *= 4
    for cut in reversed([e for e in ends[: MAX_TOKENS - 2] if e > 0]):  # re-tokenising the cut text can add a token
        if len(tok.encode(embedded_string(sec.heading_path, text[start:start + cut])).ids) <= MAX_TOKENS:
            return start + cut
    return start + 1
