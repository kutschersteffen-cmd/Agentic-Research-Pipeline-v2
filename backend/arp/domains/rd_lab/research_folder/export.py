"""A research folder as real files: one numbered directory per step, and a README that says where each step stands."""

from __future__ import annotations

import io
import json
import zipfile

from arp.domains.rd_lab.research_folder.folder import STEPS, ResearchFolder, state_of


def as_zip(folder: ResearchFolder) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, text in _files(folder).items():
            archive.writestr(f"{folder.folder_id}/{path}", text)
    return buffer.getvalue()


def _files(folder: ResearchFolder) -> dict[str, str]:
    files = {"README.md": _readme(folder)}
    for number, step in enumerate(STEPS, start=1):
        record = folder.steps.get(step)
        if record is None:
            continue
        content = record.content
        if step == "sources":  # the texts belong to their publishers: the export names the source and links it
            content = {"sources": [{k: v for k, v in s.items() if k != "text"} for s in content["sources"]]}
        about = record.model_dump(mode="json", exclude={"content"})
        files[f"{number}-{step}/{step}.json"] = json.dumps({**about, "content": content}, indent=2, ensure_ascii=False)
        if step == "report":
            limits = "\n".join(f"- {limit}" for limit in content["limits"])
            files[f"{number}-{step}/report.md"] = f"{content['text']}\n\n## Limits\n\n{limits}\n"
    if folder.watch:
        files["8-watch/watch.json"] = json.dumps(folder.watch.model_dump(mode="json"), indent=2, ensure_ascii=False)
    return files


def _readme(folder: ResearchFolder) -> str:
    lines = [f"# {folder.title}", "", "| Step | State | Version | Approved by |", "|---|---|---|---|"]
    for number, step in enumerate(STEPS, start=1):
        record = folder.steps.get(step)
        version = record.version if record else ""
        approved = record.approval.by if record and record.approval else ""
        lines.append(f"| {number}-{step} | {state_of(folder, step).replace('_', ' ')} | {version} | {approved} |")
    return "\n".join(lines) + "\n"
