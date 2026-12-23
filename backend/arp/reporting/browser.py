"""Headless-Chromium side of the HTML deck: fit measurement, PDF and PNG output.

One browser launch per call. Fit rules are computed from a single in-page
script that reads every slot's box and scroll size; collisions and off-grid
are then judged in Python against the tokens.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from arp.config import Settings
from arp.core.errors import NotConfigured
from arp.reporting.design_checks import ANATOMY
from arp.reporting.house_style import Tokens, load_tokens
from arp.reporting.render_model import FULL_BLEED, body_box
from arp.schemas.reporting import Box, Finding

_TOL = 1.5  # px slack for sub-pixel layout rounding

_SLOTS_JS = """() => [...document.querySelectorAll('[data-slot]')].map(el => {
  const s = el.closest('section').getBoundingClientRect(), r = el.getBoundingClientRect();
  return {slide: +el.dataset.slide, slot: el.dataset.slot, x: r.left - s.left, y: r.top - s.top, w: r.width, h: r.height,
          sh: el.scrollHeight, ch: el.clientHeight, sw: el.scrollWidth, cw: el.clientWidth};
})"""


# Component slides: every drawn element, read top-anchored so overflow shows in the scroll size whatever the anchor.
_VISUAL_JS = """() => [...document.querySelectorAll('section[data-visual] [data-name]')].map(el => {
  const sec = el.closest('section'), s = sec.getBoundingClientRect(), html = el instanceof HTMLElement;
  if (html) el.style.justifyContent = 'flex-start';
  const r = el.getBoundingClientRect();
  return {slide: +sec.dataset.slide, visual: sec.dataset.visual, name: el.dataset.name, html, x: r.left - s.left, y: r.top - s.top,
          w: r.width, h: r.height, sh: el.scrollHeight, ch: el.clientHeight, sw: el.scrollWidth, cw: el.clientWidth,
          fs: parseFloat(getComputedStyle(el).fontSize) || 0};
})"""


class BrowserUnavailable(NotConfigured):
    pass


@asynccontextmanager
async def _page(html: str, scale: float = 1.0, *, javascript: bool = False):
    """`javascript` only for the vendored ELK layout: the deck HTML has no script, so no popup or WebSocket is possible otherwise."""
    try:
        from playwright.async_api import Error as PlaywrightError
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise BrowserUnavailable("HTML/PDF rendering requires optional extra: pip install 'arp[reporting]'") from exc
    t = load_tokens().canvas
    async with async_playwright() as p:
        try:
            # Settings() read per call so ARP_CHROMIUM_PATH changes take effect without a restart.
            browser = await p.chromium.launch(executable_path=Settings().chromium_path)
        except PlaywrightError as e:
            raise BrowserUnavailable(
                "Chromium is not available for the HTML deck renderer. Run `python -m playwright install chromium`, "
                f"or point ARP_CHROMIUM_PATH at an existing Chromium binary. ({str(e).splitlines()[0]})"
            ) from e
        try:
            page = await browser.new_page(
                viewport={"width": t.width, "height": t.height}, device_scale_factor=scale, java_script_enabled=javascript,
            )
            await page.route("**/*", lambda route: route.abort())  # offline: fonts and images are `data:` URLs
            await page.set_content(html)
            await page.evaluate("document.fonts.ready")
            yield page
        finally:
            await browser.close()


_FRAME_TEXT = ("headline", "subheading")  # placed by the frame, not the body grid


async def measure(html: str, tokens: Tokens | None = None) -> list[Finding]:
    tokens = tokens or load_tokens()
    g, w, h, f = tokens.grid, tokens.canvas.width, tokens.canvas.height, tokens.frame
    safe = (f.body.x, f.body.y, f.body.x + f.body.w, f.body.y + f.body.h) if f else \
        (g.margin_x, g.margin_top + g.headline_band, w - g.margin_x, h - g.margin_bottom - g.footer_band)
    async with _page(html) as page:
        boxes = await page.evaluate(_SLOTS_JS)
        visual = await page.evaluate(_VISUAL_JS)
    out: list[Finding] = _visual_fit(visual, body_box(tokens))

    def add(b, rule, msg):
        out.append(Finding(slide=b["slide"], slot=b["slot"], stage="fit", rule=rule, message=msg))

    for b in boxes:
        if b["sh"] > b["ch"] + _TOL:  # an approved subheading is never rewritten, so it gets a rule of its own
            add(b, "subheading_overflow" if b["slot"] == "subheading" else "overflow", f"ratio={b['sh'] / b['ch']:.2f}")
        if b["sw"] > b["cw"] + _TOL:
            add(b, "overflow_x", f"content {b['sw']}px wide in a {b['cw']}px slot")
        if b["slot"] not in _FRAME_TEXT and not (f and b["slot"] in ("title", "subtitle")) and (b["x"] < safe[0] - _TOL or b["y"] < safe[1] - _TOL or b["x"] + b["w"] > safe[2] + _TOL or b["y"] + b["h"] > safe[3] + _TOL):
            add(b, "off_grid", "slot box leaves the grid's safe area")
    for i, a in enumerate(boxes):
        for b in boxes[i + 1 :]:
            if a["slide"] == b["slide"] and {a["slot"], b["slot"]} != set(_FRAME_TEXT) and a["x"] < b["x"] + b["w"] - _TOL and b["x"] < a["x"] + a["w"] - _TOL \
                    and a["y"] < b["y"] + b["h"] - _TOL and b["y"] < a["y"] + a["h"] - _TOL:
                add(b, "collision", f"overlaps {a['slot']}")
    return out


def _visual_fit(boxes: list[dict], body: Box) -> list[Finding]:
    """Component slides: `overflow` (text taller than its box, or a body element outside the body box) and `overflow_x`."""
    out = []

    def add(b, rule, msg):
        out.append(Finding(slide=b["slide"], slot=b["name"], stage="fit", rule=rule, message=msg))

    for b in boxes:
        # Geist's glyph box (1.3em) overhangs its 1.2 line height by 0.05em top and bottom; only that much is tolerated.
        if b["html"] and b["ch"] and b["sh"] > b["ch"] + _TOL + 0.1 * b["fs"]:
            add(b, "overflow", f"ratio={b['sh'] / b['ch']:.2f}")
        if b["html"] and b["sw"] > b["cw"] + _TOL:
            add(b, "overflow_x", f"content {b['sw']}px wide in a {b['cw']}px box")
        if b["visual"] not in FULL_BLEED and not b["name"].startswith(ANATOMY) and (
                b["y"] < body.y - _TOL or b["y"] + b["h"] > body.y + body.h + _TOL or b["x"] < body.x - _TOL or b["x"] + b["w"] > body.x + body.w + _TOL):
            add(b, "overflow", f"ratio={(b['y'] + b['h'] - min(b['y'], body.y)) / body.h:.2f} (outside the body box)")
    return out


async def write_pdf(html: str, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    async with _page(html) as page:
        await page.pdf(path=str(out), width="1920px", height="1080px", print_background=True)
    return out


def print_a4_pdf(html: str) -> bytes:
    """An HTML page as an A4 portrait PDF (backgrounds on); the page sets its own margins. Call from a worker thread."""
    return print_a4_pdfs([html])[0]


def print_a4_pdfs(pages: list[str]) -> list[bytes]:
    """The same for several HTML pages, each a PDF of its own, from one browser."""
    async def render() -> list[bytes]:
        files = []
        async with _page("") as page:
            for html in pages:
                await page.set_content(html)
                await page.evaluate("document.fonts.ready")
                files.append(await page.pdf(format="A4", print_background=True, prefer_css_page_size=True))
        return files

    return asyncio.run(render())


_OVERFLOW_JS = """() => [...document.querySelectorAll('[data-slot]')]
  .filter(el => el.scrollHeight > el.clientHeight + 1 || el.scrollWidth > el.clientWidth + 1)
  .map(el => el.closest('.page') ? [...document.querySelectorAll('.page')].indexOf(el.closest('.page')) + 1 + ':' + el.dataset.slot : el.dataset.slot)"""


def overflowing_slots(html: str) -> list[str]:
    """`<page>:<slot>` of every `[data-slot]` whose content is larger than its box. Call from a worker thread."""

    async def measure_slots() -> list[str]:
        async with _page(html) as page:
            return await page.evaluate(_OVERFLOW_JS)

    return asyncio.run(measure_slots())


async def write_pngs(html: str, out_dir: Path, scale: float = 0.5) -> list[Path]:
    """One page-NNN.png per slide. Call after write_pdf so the PNGs' mtime is newer than the PDF's
    (preview.ensure_preview_images treats them as fresh); zero padding keeps sorted() right past 9 slides."""
    out_dir.mkdir(parents=True, exist_ok=True)
    async with _page(html, scale) as page:
        paths = []
        for n, el in enumerate(await page.query_selector_all("section.slide"), 1):
            paths.append(out_dir / f"page-{n:03d}.png")
            await el.screenshot(path=str(paths[-1]))
    return paths
