from __future__ import annotations

import json
import shutil
from pathlib import Path

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from arp.config import get_settings
from arp.core.atomic_io import atomic_write_bytes, atomic_write_text, read_text_utf8
from arp.core.safe_path import UnsafeIdentifierError, safe_id
from arp.db.json_document_repo import JsonDocumentRepo
from arp.db.session import require_dsn, transaction
from arp.schemas.common import new_id, now_iso
from arp.schemas.reporting import (
    Deck,
    Finding,
    ReportImage,
    ReportManifest,
    ReportPlan,
    ReportRequest,
    StagedImage,
    Storyline,
    TemplateStyleProfile,
)
from arp.storage.report_images import ImageError, LoadedImage, check_focus, check_name, decode_image

# What a report consists of besides its rendered files, one `app_documents` namespace each, keyed by report id.
MANIFESTS, REQUESTS, PLANS, STORYLINES, DECKS, FINDINGS = (
    "report_manifests", "report_requests", "report_plans", "report_storylines", "report_decks", "report_findings")
# The file each one was before it moved to Postgres.
_OLD_FILES = {MANIFESTS: "manifest.json", REQUESTS: "request.json", PLANS: "plan.json", STORYLINES: "storyline.json",
              DECKS: "deck.json", FINDINGS: "findings.json"}


def _without_nul(value):
    """The JSON value without NUL characters, which Postgres refuses in a text."""
    if isinstance(value, str):
        return value.replace("\x00", "")
    if isinstance(value, list):
        return [_without_nul(v) for v in value]
    return {k: _without_nul(v) for k, v in value.items()} if isinstance(value, dict) else value


class ReportingStore:
    """A report's manifest, request, plan, storyline, deck and findings are JSON documents in Postgres. Files stay files:
    rendered output, previews and images under `reports/<report_id>/`, a template's style under
    `report_templates/<template_id>/`, a staged image upload under `report_images/<image_id>/`."""

    def __init__(self, reports_dir: Path, templates_dir: Path, images_dir: Path | None = None) -> None:
        self.reports_dir = reports_dir
        self.templates_dir = templates_dir
        self.images_dir = images_dir or templates_dir.parent / "report_images"

    # ---- reports ----

    def report_dir(self, report_id: str) -> Path:
        d = self.reports_dir / safe_id(report_id, label="report_id")
        d.mkdir(parents=True, exist_ok=True)
        return d

    def output_path(self, report_id: str, filename: str) -> Path:
        return self.report_dir(report_id) / filename

    def preview_dir(self, report_id: str) -> Path:
        return self.report_dir(report_id) / "preview"

    @staticmethod
    def _documents(namespace: str) -> JsonDocumentRepo:
        return JsonDocumentRepo(require_dsn(get_settings()), namespace)

    def _save(self, namespace: str, report_id: str, document: BaseModel) -> None:
        self._documents(namespace).put(safe_id(report_id, label="report_id"), _without_nul(document.model_dump(mode="json")))

    def _load(self, namespace: str, report_id: str) -> dict | None:
        return self._documents(namespace).get(safe_id(report_id, label="report_id"))

    def save_manifest(self, manifest: ReportManifest) -> None:
        manifest.updated_at = now_iso()
        self._save(MANIFESTS, manifest.report_id, manifest)

    def load_manifest(self, report_id: str) -> ReportManifest | None:
        document = self._load(MANIFESTS, report_id)
        if document is None:
            return None
        manifest = ReportManifest.model_validate(document)
        manifest.has_deck = self._documents(DECKS).exists(report_id)
        return manifest

    def save_request(self, report_id: str, request: ReportRequest) -> None:
        self._save(REQUESTS, report_id, request)

    def load_request(self, report_id: str) -> ReportRequest | None:
        document = self._load(REQUESTS, report_id)
        return ReportRequest.model_validate(document) if document is not None else None

    def save_plan(self, report_id: str, plan: ReportPlan) -> None:
        self._save(PLANS, report_id, plan)

    def load_plan(self, report_id: str) -> ReportPlan | None:
        document = self._load(PLANS, report_id)
        return ReportPlan.model_validate(document) if document is not None else None

    # House deck: the storyline (approved by a human), the deck (filled slides), the findings.

    def save_storyline(self, report_id: str, storyline: Storyline) -> None:
        self._save(STORYLINES, report_id, storyline)

    def load_storyline(self, report_id: str) -> Storyline | None:
        document = self._load(STORYLINES, report_id)
        return Storyline.model_validate(document) if document is not None else None

    def save_deck(self, report_id: str, deck: Deck) -> None:
        self._save(DECKS, report_id, deck)

    def load_deck(self, report_id: str) -> Deck | None:
        document = self._load(DECKS, report_id)
        return Deck.model_validate(document) if document is not None else None

    def save_findings(self, report_id: str, findings: list[Finding]) -> None:
        self._documents(FINDINGS).put(safe_id(report_id, label="report_id"), {"findings": _without_nul([f.model_dump(mode="json") for f in findings])})

    def load_findings(self, report_id: str) -> list[Finding]:
        document = self._load(FINDINGS, report_id) or {"findings": []}
        return [Finding.model_validate(f) for f in document["findings"]]

    def list_reports(self) -> list[ReportManifest]:
        with transaction(require_dsn(get_settings())) as session:
            rows = session.execute(text("""
                SELECT payload, EXISTS (SELECT 1 FROM app_documents d WHERE d.namespace = :decks AND d.doc_key = m.doc_key)
                FROM app_documents m WHERE namespace = :manifests"""), {"manifests": MANIFESTS, "decks": DECKS}).all()
        manifests: list[ReportManifest] = []
        for document, has_deck in rows:
            try:
                manifest = ReportManifest.model_validate(document)
            except ValueError:  # written by a version with other fields
                continue
            manifest.has_deck = has_deck
            manifests.append(manifest)
        # newest first; the id is random and says nothing about age
        return sorted(manifests, key=lambda m: (m.created_at, m.report_id), reverse=True)

    def delete_report(self, report_id: str) -> None:
        shutil.rmtree(self.report_dir(report_id))
        for namespace in _OLD_FILES:
            self._documents(namespace).delete(report_id)

    def import_files(self) -> tuple[int, list[str]]:
        """`arp db init-postgres`: copies the reports that older versions kept as JSON files into Postgres. Returns how many
        and what it skipped as damaged. A report that is there already stays as it is; the files are not touched."""
        imported, skipped = 0, []
        for path in sorted(self.reports_dir.glob("*/manifest.json")):
            report_id = path.parent.name
            if self._documents(MANIFESTS).exists(report_id):
                continue
            try:
                self._import_report(report_id, path.parent)
                imported += 1
            except (OSError, ValueError, DBAPIError) as exc:  # one damaged report must not stop the others
                skipped.append(f"skipped report {report_id}: {str(exc).splitlines()[0]}")
        return imported, skipped

    def _import_report(self, report_id: str, folder: Path) -> None:
        documents = {namespace: _without_nul(json.loads(read_text_utf8(folder / name)))
                     for namespace, name in _OLD_FILES.items() if (folder / name).exists()}
        ReportManifest.model_validate(documents[MANIFESTS])
        for namespace, document in reversed(documents.items()):  # the manifest last: with it the report counts as copied
            self._documents(namespace).put_if_absent(report_id, {"findings": document} if namespace == FINDINGS else document)

    # ---- images (house deck) ----

    def stage_image(self, data: bytes, filename: str) -> StagedImage:
        """Checks an upload and keeps it until a request names it by `image_id`."""
        img = decode_image(data, filename)
        staged = StagedImage(image_id=new_id("img"), media_type=img.media_type, width=img.width, height=img.height, sha256=img.sha256)
        d = self.images_dir / staged.image_id
        d.mkdir(parents=True, exist_ok=True)
        atomic_write_bytes(d / f"image.{img.ext}", img.data)
        atomic_write_text(d / "meta.json", staged.model_dump_json(indent=2))
        return staged

    def load_staged_image(self, image_id: str) -> tuple[StagedImage, bytes] | None:
        try:
            d = self.images_dir / safe_id(image_id, label="image_id")
        except UnsafeIdentifierError:
            return None
        meta = d / "meta.json"
        if not meta.exists():
            return None
        staged = StagedImage.model_validate_json(read_text_utf8(meta))
        ext = "png" if staged.media_type == "image/png" else "jpg"
        return staged, (d / f"image.{ext}").read_bytes()

    def save_report_image(self, report_id: str, name: str, data: bytes, alt: str = "", focus: list[float] | None = None) -> ReportImage:
        check_name(name)
        img = decode_image(data, name)
        entry = ReportImage(
            name=name, alt=alt, focus=check_focus(name, focus),
            media_type=img.media_type, width=img.width, height=img.height, sha256=img.sha256,
        )
        d = self.report_dir(report_id) / "images"
        d.mkdir(exist_ok=True)
        atomic_write_bytes(d / f"{name}.{img.ext}", img.data)
        return entry

    def report_image_path(self, report_id: str, name: str) -> Path:
        """The stored file of image `name`; raises ImageError for a name that can't be one."""
        check_name(name)
        d = self.report_dir(report_id) / "images"
        jpg = d / f"{name}.jpg"
        return jpg if jpg.exists() else d / f"{name}.png"

    def read_report_image(self, report_id: str, name: str) -> bytes | None:
        """The stored bytes of image `name`, or None when there is none."""
        path = self.report_image_path(report_id, name)
        return path.read_bytes() if path.exists() else None

    def load_report_images(self, report_id: str, request: ReportRequest) -> dict[str, LoadedImage]:
        out: dict[str, LoadedImage] = {}
        for entry in request.images:
            if not isinstance(entry, ReportImage):
                raise ImageError(f"image '{entry.name}' was never stored with report {report_id!r}")
            try:
                data = self.report_image_path(report_id, entry.name).read_bytes()
            except FileNotFoundError:  # never say where the file was
                raise ImageError(f"image '{entry.name}' is missing from report {report_id!r}") from None
            out[entry.name] = LoadedImage(entry=entry, data=data)
        return out

    def copy_report_images(self, source_id: str, target_id: str) -> None:
        """A re-run renders on its own: it gets a copy of the source's images."""
        src = self.report_dir(source_id) / "images"
        if src.is_dir():
            shutil.copytree(src, self.report_dir(target_id) / "images")

    # ---- template styles ----

    def template_dir(self, template_id: str) -> Path:
        d = self.templates_dir / safe_id(template_id, label="template_id")
        d.mkdir(parents=True, exist_ok=True)
        return d

    def template_style_path(self, template_id: str) -> Path:
        return self.template_dir(template_id) / "style.json"

    def template_source_path(self, template_id: str, filename: str) -> Path:
        return self.template_dir(template_id) / filename

    def template_font_dir(self, template_id: str) -> Path:
        return self.template_dir(template_id) / "fonts"

    def save_template_style(self, style: TemplateStyleProfile) -> None:
        atomic_write_text(self.template_style_path(style.template_id), style.model_dump_json(indent=2))

    def load_template_style(self, template_id: str) -> TemplateStyleProfile | None:
        path = self.template_style_path(template_id)
        if not path.exists():
            return None
        return TemplateStyleProfile.model_validate_json(read_text_utf8(path))

    def list_template_styles(self) -> list[TemplateStyleProfile]:
        styles: list[TemplateStyleProfile] = []
        if not self.templates_dir.exists():
            return styles
        for d in sorted(self.templates_dir.iterdir(), reverse=True):
            sp = d / "style.json"
            if not sp.exists():
                continue
            try:
                styles.append(TemplateStyleProfile.model_validate_json(read_text_utf8(sp)))
            except (json.JSONDecodeError, OSError, ValueError):
                continue
        return styles
