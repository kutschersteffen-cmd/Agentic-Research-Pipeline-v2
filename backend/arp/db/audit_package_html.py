"""The readable page of an audit package (spec audit-package): one self-contained HTML document, no script, no link,
no image, that prints on A4 ("Save as PDF" in the browser makes the PDF). It renders the `package.json` dict and
nothing else, so page and JSON cannot disagree. Every database text is escaped; a document URL becomes a link only
when it is http or https."""

from __future__ import annotations

import json
from html import escape

_STYLE = """
body{font:14px/1.45 system-ui,sans-serif;color:#111;margin:2rem auto;max-width:56rem;padding:0 1rem}
h1{font-size:1.5rem}h2{font-size:1.15rem;margin-top:2rem;border-bottom:1px solid #999}h3{font-size:1rem;margin:1rem 0 .3rem}
dl{display:grid;grid-template-columns:max-content 1fr;gap:.15rem 1rem;margin:0}dt{color:#555}dd{margin:0}
code,dd,li{overflow-wrap:anywhere}ul{margin:.2rem 0;padding-left:1.2rem}li{margin-bottom:.4rem}
table{border-collapse:collapse}td,th{border:1px solid #bbb;padding:.15rem .4rem;text-align:left}
@media print{@page{size:A4;margin:15mm}body{margin:0;max-width:none}h2,h3{break-after:avoid}li,tr{break-inside:avoid}}
"""


def _text(value) -> str:
    """A database value as text; JSON values (a number, a dict) as their JSON, a missing one as a dash."""
    if value is None:
        return "–"
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True)


def _e(value) -> str:
    return escape(_text(value))


def _pairs(rows: list[tuple[str, object]]) -> str:
    return "<dl>" + "".join(f"<dt>{escape(label)}</dt><dd>{_e(v)}</dd>" for label, v in rows) + "</dl>"


def _items(lines: list[str], empty: str) -> str:
    return "<ul>" + "".join(f"<li>{line}</li>" for line in lines) + "</ul>" if lines else f"<p>{escape(empty)}</p>"


def _link(url: str | None) -> str:
    if url and url.lower().startswith(("http://", "https://")):
        return f'<a href="{escape(url)}">{escape(url)}</a>'
    return _e(url)


def _call(c: dict) -> str:
    return (f"<strong>{_e(c['role'])}</strong> · {_e(c['provider'])} · {_e(c['model'])} (revision {_e(c['model_revision'])},"
            f" configured {_e(c['configured_model'])}) · prompt version {_e(c['prompt_version'])}"
            f"<br>system_sha256 <code>{_e(c['system_sha256'])}</code>"
            f"<br>prompt_sha256 <code>{_e(c['prompt_sha256'])}</code> · prompt length {len(c['prompt'])} characters"
            f" · error {_e(c['error'])}")


def _call_of(call_id: int, calls: dict[int, dict]) -> str:
    return _call(calls[call_id]) if call_id in calls else f"Call {call_id}: prompt and answer were deleted after the retention period"


def _value(o: dict) -> str:
    facts = [f"fact {f['id']}: {_e(f['status'])}, valid from {_e(f['valid_from'])}, valid to {_e(f['valid_to'])}"
             for f in o["facts"]]
    head = _pairs([
        ("Value", f"{_text(o['value'])} {o['unit'] or ''}".strip()), ("Value state", o["value_state"]),
        ("Source kind", o["source_kind"]), ("Route", o["route"]), ("Confidence", o["confidence"]),
        ("Run", o["run_id"])])
    return head + _items(facts, "No fact rows.")


def _evidence(o: dict, titles: dict[str, str]) -> str:
    return _items([
        f"<strong>{_e(titles.get(c['doc_id'], c['doc_id']))}</strong>, page {_e(c['page'])}: “{_e(c['quote'])}”"
        f" · characters {_e(c['char_start'])}–{_e(c['char_end'])} · parser {_e(c['parser_version'])}"
        f" · grounded {_e(c['grounded'])}" for c in o["citations"]], "No citations.")


def _checks(o: dict) -> str:
    checks = o["checks"] if isinstance(o["checks"], list) else []
    lines = [f"{_e(c.get('check_id'))}: {_e(c.get('outcome'))} {_e(c.get('detail') or '')}".strip()
             for c in checks if isinstance(c, dict)]
    d = o["model_diversity"]
    lines.append(f"Model diversity: extractor models {_e(', '.join(d['extractor_models']) or None)};"
                 f" verifier models {_e(', '.join(d['verifier_models']) or None)}")
    return _items(lines, "")


def _review(o: dict) -> str:
    lines = [f"{_e(a['decision'])} by {_e(a['reviewer'])} at {_e(a['decided_at'])}: {_e(a['comment'])}"
             for a in o["approvals"]]
    lines += [f"cosigned by {_e(c['reviewer'])} at {_e(c['decided_at'])}" for c in o["cosigns"]]
    return _items(lines, "No human decision recorded.")


def _observation(o: dict, calls: dict[int, dict], titles: dict[str, str]) -> str:
    period = o["period_end"] or "no period"
    return (f"<section><h2>{_e(o['field_id'])} · {_e(o['company']['name'])} · {_e(period)}</h2>"
            f"<h3>Value</h3>{_value(o)}<h3>Evidence</h3>{_evidence(o, titles)}"
            f"<h3>Model calls</h3>{_items([_call_of(i, calls) for i in o['model_call_ids']], 'No model calls.')}"
            f"<h3>Checks</h3>{_checks(o)}<h3>Human review</h3>{_review(o)}</section>")


def _run_block(package: dict, calls: dict[int, dict]) -> str:
    run = package["run"]
    attempts = "".join(
        f"<tr><td>{_e(a['attempt_no'])}</td><td>{_e(a['status'])}</td><td>{_e(a['started_at'])}</td>"
        f"<td>{_e(a['ended_at'])}</td><td>{_e(a['principal'])}</td></tr>" for a in run["attempts"])
    seen = {i for o in package["observations"] for i in o["model_call_ids"]}
    loose = [_call(c) for i, c in calls.items() if i not in seen]
    head = _pairs([("Run type", run["run_type"]), ("Status", run["status"]), ("Model", run["model"]),
                   ("Verifier model", run["verifier_model"])])
    return (f"<section>{head}"
            f"<table><tr><th>Attempt</th><th>Status</th><th>Started</th><th>Ended</th><th>Principal</th></tr>{attempts}</table>"
            f"<h3>Run-level model calls</h3>{_items(loose, 'No run-level model calls.')}</section>")


def _documents(package: dict) -> str:
    docs = [f"<strong>{_e(d['title'])}</strong> · {_e(d['doc_type'])} · published {_e(d['published_at'])}"
            f" · {_link(d['source_url'])}<br>content_key <code>{_e(d['content_key'])}</code>"
            f"<br>document_sha256 <code>{_e(d['document_sha256'] or 'not available')}</code>" for d in package["documents"]]
    return f"<h2>Documents</h2>{_items(docs, 'No documents.')}"


def _about(package: dict) -> str:
    by = package["generated_by"]
    return ("<h2>About this package</h2>" + _pairs([
        ("Generated at", package["generated_at"]), ("Generated by", f"{by['name']} ({by['user_id']}, {by['role']})"),
        ("Package version", package["package_version"])])
        + "<p>Full system and prompt texts and model answers are in package.json.</p>")


def render_html(package: dict) -> str:
    scope = package["scope"]
    title = (f"Audit package · observation {scope['observation_id']}" if scope["kind"] == "observation"
             else f"Audit package · run {scope['run_id']}")
    calls = {c["call_id"]: c for c in package["model_calls"]}
    titles = {d["doc_id"]: d["title"] for d in package["documents"]}
    run_block = _run_block(package, calls) if scope["kind"] == "run" else ""
    body = "".join(_observation(o, calls, titles) for o in package["observations"])
    return (f"<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>{escape(title)}</title>"
            f"<style>{_STYLE}</style></head><body><h1>{escape(title)}</h1>{run_block}{body}"
            f"{_documents(package)}{_about(package)}</body></html>")
