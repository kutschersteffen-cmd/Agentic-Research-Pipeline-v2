from __future__ import annotations

import asyncio
import shutil
from pathlib import Path
from typing import Literal

import typer

from arp.cli._shared import _reporting_store
from arp.config import get_settings
from arp.llm.factory import build_llm_client
from arp.reporting.service import ReportingService
from arp.reporting.storyline import content_cap
from arp.schemas.reporting import (
    AudienceProfile,
    DeckSettings,
    LayoutInstructions,
    OutputFormat,
    QuantitativeDataset,
    ReportImageIn,
    ReportRequest,
    RunRef,
)
from arp.storage.report_images import ImageError, check_known, check_name, check_unique_and_count, decode_image, parse_focus
from arp.storage.reporting_store import ReportingStore

reporting_app = typer.Typer(help="Presentation & Reporting Tool: LLM-drafted content plan, deterministically rendered to pptx/docx/pdf.")


def _build_request(
    *,
    title: str,
    notes: Path,
    data: list[Path],
    template_id: str | None,
    format: OutputFormat,
    audience_level: str,
    audience_description: str,
    target_length: int | None,
    layout_notes: str,
    include_appendix: bool,
    goal: str = "",
    theme: str = "light",
    run_ref: list[str] = (),
    deck: DeckSettings | None = None,
) -> ReportRequest:
    datasets = [QuantitativeDataset.model_validate_json(p.read_text()) for p in data]
    try:
        run_refs = [RunRef(kind=kind, ref_id=ref_id) for kind, _, ref_id in (r.partition(":") for r in run_ref)]
    except ValueError as exc:
        raise typer.BadParameter(f"--run-ref takes kind:id, kind one of decision|run ({exc})") from exc
    return ReportRequest(
        title=title,
        goal=goal,
        run_refs=run_refs,
        qualitative_notes=notes.read_text(),
        datasets=datasets,
        audience=AudienceProfile(level=audience_level, description=audience_description),
        layout=LayoutInstructions(
            output_format=format, target_length=target_length, free_instructions=layout_notes, include_appendix=include_appendix, theme=theme,
        ),
        template_id=template_id,
        deck=deck or DeckSettings(),
    )


def _copy_rendered_output(store: ReportingStore, manifest, out: Path) -> None:
    output_path = store.output_path(manifest.report_id, manifest.output_filename)
    shutil.copyfile(output_path, out)


def _pairs(values: list[str], flag: str) -> list[tuple[str, str]]:
    out = []
    for v in values:
        name, sep, rest = v.partition("=")
        if not sep:
            raise ImageError(f"{flag} takes NAME=VALUE (got {v!r})")
        out.append((name, rest))
    return out


def _stage_cli_images(
    store: ReportingStore, format: OutputFormat, image: list[str], image_alt: list[str], image_focus: list[str], cover_image: str | None,
) -> list[ReportImageIn]:
    """Checks every image flag and file, then stages the files: a bad one fails before any report exists."""
    given = [flag for flag, v in (("--image", image), ("--image-alt", image_alt), ("--image-focus", image_focus), ("--cover-image", cover_image)) if v]
    try:
        if given and format != OutputFormat.HOUSE_DECK:
            raise ImageError(f"{given[0]} needs --format house_deck")
        files = []
        for name, path in _pairs(image, "--image"):
            check_name(name)
            if not Path(path).is_file():
                raise ImageError(f"image '{name}': file not found: {path}")
            data = Path(path).read_bytes()
            decode_image(data, name)
            files.append((name, data))
        names = [n for n, _ in files]
        check_unique_and_count(names)
        focus = {n: parse_focus(n, v) for n, v in _pairs(image_focus, "--image-focus")}
        alt = dict(_pairs(image_alt, "--image-alt"))
        for n in [*alt, *focus, *([cover_image] if cover_image else [])]:
            check_known(n, names)
        if too_long := [n for n, a in alt.items() if len(a) > 200]:
            raise ImageError(f"alt text for '{too_long[0]}' is longer than 200 characters")
        return [
            ReportImageIn(image_id=store.stage_image(data, name).image_id, name=name, alt=alt.get(name, ""), focus=focus.get(name))
            for name, data in files
        ]
    except ImageError as exc:
        # Printed plainly rather than as typer.BadParameter: rich would wrap the message inside its error box.
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc


_REQUEST_OPTIONS = {
    "title": typer.Option(...),
    "notes": typer.Option(..., exists=True, help="Text file with the qualitative notes/analysis to work from."),
    "data": typer.Option([], help="One or more QuantitativeDataset JSON files (see `arp report add-dataset`)."),
    "template_id": typer.Option(None, help="A previously ingested template's template_id (`arp report ingest-template`)."),
    "format": typer.Option(OutputFormat.PPTX),
    "audience_level": typer.Option("general", help="executive | technical | general"),
    "audience_description": typer.Option(""),
    "target_length": typer.Option(None, help="Target slide/section count."),
    "layout_notes": typer.Option("", help="Free-text layout/style direction."),
    "include_appendix": typer.Option(False),
}


@reporting_app.command("plan")
def reporting_plan(
    title: str = _REQUEST_OPTIONS["title"],
    notes: Path = _REQUEST_OPTIONS["notes"],
    out: Path = typer.Option(..., help="Where to write the drafted ReportPlan JSON, for hand-editing."),
    data: list[Path] = _REQUEST_OPTIONS["data"],
    template_id: str = _REQUEST_OPTIONS["template_id"],
    format: OutputFormat = _REQUEST_OPTIONS["format"],
    audience_level: str = _REQUEST_OPTIONS["audience_level"],
    audience_description: str = _REQUEST_OPTIONS["audience_description"],
    target_length: int = _REQUEST_OPTIONS["target_length"],
    layout_notes: str = _REQUEST_OPTIONS["layout_notes"],
    include_appendix: bool = _REQUEST_OPTIONS["include_appendix"],
    goal: str = typer.Option("", help="House deck: the decision or question the deck serves."),
    theme: Literal["light", "dark"] = typer.Option("light", metavar="light|dark", help="House deck colour mode."),
    run_ref: list[str] = typer.Option([], help="House deck: pipeline output to load as data, kind:id (kind is decision or run); repeatable."),
    max_slides: int = typer.Option(12, min=3, max=25, help="House deck: most content slides (the executive profile keeps at most 8)."),
    profile: Literal["executive", "client_pitch", "committee", "workshop"] = typer.Option("committee", help="House deck: storyline arc."),
    purpose: Literal["recommendation", "review", "process", "briefing"] = typer.Option("recommendation", help="House deck: what the deck is for."),
    detail: Literal["concise", "balanced", "comprehensive"] = typer.Option("balanced", help="House deck: how much detail per slide."),
    image: list[str] = typer.Option([], help="House deck: an image the deck may show, NAME=PATH (PNG or JPEG); repeatable."),
    image_alt: list[str] = typer.Option([], help="House deck: alt text for an image, NAME=TEXT; repeatable."),
    image_focus: list[str] = typer.Option([], help="House deck: the point a crop keeps, NAME=X,Y (each 0 to 1); repeatable."),
    cover_image: str = typer.Option(None, help="House deck: the registered image drawn behind the cover."),
) -> None:
    """Drafts a ReportPlan (the one LLM call) and stops -- does not render.
    Review/edit the written plan JSON by hand, then either push your edits
    back with `arp report update-plan <report_id> <edited.json>` or render
    the plan as-is with `arp report render <report_id> --out <file>`."""
    settings = get_settings()
    llm = build_llm_client(settings)
    store = _reporting_store()
    request = _build_request(
        title=title, notes=notes, data=data, template_id=template_id, format=format,
        audience_level=audience_level, audience_description=audience_description,
        target_length=target_length, layout_notes=layout_notes, include_appendix=include_appendix,
        goal=goal, theme=theme, run_ref=run_ref,
        deck=DeckSettings(profile=profile, purpose=purpose, detail=detail, max_slides=max_slides, cover_image=cover_image),
    )
    if format == OutputFormat.HOUSE_DECK and target_length and target_length > content_cap(request):
        raise typer.BadParameter(
            f"--target-length {target_length} is more than the deck keeps ({content_cap(request)}); raise --max-slides or pick another --profile",
            param_hint="--target-length",
        )
    request.images = _stage_cli_images(store, format, image, image_alt, image_focus, cover_image)
    service = ReportingService(store, settings)
    manifest = asyncio.run(service.create_and_plan(request, llm))
    if format == OutputFormat.HOUSE_DECK:
        storyline = store.load_storyline(manifest.report_id)
        out.write_text(storyline.model_dump_json(indent=2))
        for i, s in enumerate(storyline.slides, 1):
            typer.echo(f"{i}. {s.headline}")
        typer.echo(f"Storyline written to {out}. When the headlines are right: arp report approve {manifest.report_id}")
        return
    plan = store.load_plan(manifest.report_id)
    out.write_text(plan.model_dump_json(indent=2))
    typer.echo(f"Report {manifest.report_id} planned ({len(plan.sections)} section(s)). Plan written to {out}")
    typer.echo(f"Edit {out} then run: arp report update-plan {manifest.report_id} {out}")
    typer.echo(f"When ready: arp report render {manifest.report_id} --out <output file>")


@reporting_app.command("approve")
def reporting_approve(report_id: str) -> None:
    """House deck: approves the drafted storyline and builds the deck: output.pdf, output.pptx and slide previews."""
    store = _reporting_store()
    try:
        manifest = asyncio.run(ReportingService(store).approve_storyline(report_id, build_llm_client(get_settings())))
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    findings = store.load_findings(report_id)
    typer.echo(f"Report {report_id} built: {', '.join(manifest.output_files)} ({len(findings)} finding(s))")
    for f in findings:
        typer.echo(f"  slide {f.slide}{f' [{f.slot}]' if f.slot else ''} {f.stage}/{f.rule}: {f.message}")


@reporting_app.command("rerun")
def reporting_rerun(report_id: str) -> None:
    """House deck: re-runs an approved storyline on fresh pipeline data, as a new report."""
    settings = get_settings()
    try:
        manifest = asyncio.run(ReportingService(_reporting_store(), settings).rerun(report_id, build_llm_client(settings)))
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"Report {manifest.report_id}: {manifest.status.value}")


@reporting_app.command("run")
def reporting_run(
    title: str = _REQUEST_OPTIONS["title"],
    notes: Path = _REQUEST_OPTIONS["notes"],
    out: Path = typer.Option(..., help="Where to write the rendered output file."),
    data: list[Path] = _REQUEST_OPTIONS["data"],
    template_id: str = _REQUEST_OPTIONS["template_id"],
    format: OutputFormat = _REQUEST_OPTIONS["format"],
    audience_level: str = _REQUEST_OPTIONS["audience_level"],
    audience_description: str = _REQUEST_OPTIONS["audience_description"],
    target_length: int = _REQUEST_OPTIONS["target_length"],
    layout_notes: str = _REQUEST_OPTIONS["layout_notes"],
    include_appendix: bool = _REQUEST_OPTIONS["include_appendix"],
) -> None:
    """End-to-end: drafts a ReportPlan (one LLM call) and renders it
    immediately, with no review step. For a review-before-render
    workflow, use `arp report plan` + (optionally) `arp report
    update-plan` + `arp report render` instead."""
    settings = get_settings()
    llm = build_llm_client(settings)
    store = _reporting_store()
    request = _build_request(
        title=title, notes=notes, data=data, template_id=template_id, format=format,
        audience_level=audience_level, audience_description=audience_description,
        target_length=target_length, layout_notes=layout_notes, include_appendix=include_appendix,
    )
    service = ReportingService(store)
    try:
        manifest = asyncio.run(service.run(request, llm))
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    if manifest.status.value == "failed":
        typer.echo(f"Failed: {manifest.error}", err=True)
        raise typer.Exit(1)
    _copy_rendered_output(store, manifest, out)
    typer.echo(f"Report {manifest.report_id} rendered to {out}")

