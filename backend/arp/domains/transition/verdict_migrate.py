"""`arp db verdict-migrate` (spec one-verdict-engine, slice 2): what the move to one verdict engine does to what is stored.

Without `apply` nothing is written to the database; the report goes into the folder (`diff.csv`, `not_carried.csv`,
`live_grades.csv`, `assessments/<id>.csv`). With `apply` it also creates drafts, never touching an existing version: for a
live framework whose components have no metrics, one draft that carries the metrics of the scorecard group with the id
of the component; for a format-1 rating, a format-2 draft. A second person ratifies them. Slice 4 removes this file
together with the code it reads.
"""

from __future__ import annotations

import csv
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy import select

from arp.config import get_settings
from arp.core.auth import Principal
from arp.core.csv_safe import csv_row
from arp.db.postgres_models import AssessmentIssuerScoreModel, AssessmentSnapshotModel
from arp.domains.transition import ratings
from arp.domains.transition.assessments import export_csv
from arp.domains.transition.framework_companies import company_details
from arp.domains.transition.framework_metrics import check_metrics, data_types
from arp.domains.transition.framework_store import FrameworkStore
from arp.domains.transition.frameworks import unscored_settings
from arp.domains.transition.handoffs import GRADES, _grade_rows
from arp.domains.transition.ratings_engine import Definition2
from arp.domains.transition.scorecard.definition import GroupSpec, ScorecardDefinition
from arp.domains.transition.scorecards import latest_ratified
from arp.domains.transition.store import Conflict, Invalid, tx

DIFF_HEADER = ["kind", "id", "version", "company", "issuer_ref", "old_score", "old_grade", "new_score", "new_grade"]
NOT_CARRIED_HEADER = ["kind", "id", "item", "reason"]
LIVE_HEADER = ["issuer_ref", "grade", "source_id", "new_grade"]
_METRIC_RULES = ("yes_no", "scale", "enum")
_UNSUPPORTED = {"peer_min_max": "peer_min_max is not supported", "raw_weighted_sum": "raw_weighted_sum is not supported"}


def _write(path: Path, header: list[str], rows: list[list]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(csv_row("" if v is None else v for v in row) for row in rows)


def _metric(spec) -> dict:
    return {"field_id": spec.id, "weight": spec.weight, "missing_policy": spec.missing_policy, "rule": spec.rule.model_dump(mode="json")}


# --- frameworks -----------------------------------------------------------------------------------------------------


def _carried(group: GroupSpec, types: dict[str, str], taken: set[str]) -> tuple[list[dict], list[tuple[str, str]]]:
    """(the group's metrics, [(item, reason)] for what is left out); `taken` holds the fields carried so far, and grows."""
    metrics, left_out = [], []
    if group.normalisation != "pct_of_max":
        return [], [(group.id, _UNSUPPORTED[group.normalisation])]
    if group.cap is not None:
        left_out.append((group.id, "group cap"))
    for spec in group.indicators:
        item = f"{group.id}.{spec.id}"
        if spec.rule.type not in _METRIC_RULES:
            left_out.append((item, "conditional rule"))
        elif spec.id not in types:
            left_out.append((item, "unknown field"))
        elif spec.id in taken:
            left_out.append((item, "field used more than once"))
        else:
            taken.add(spec.id)
            metrics.append(_metric(spec))
    return metrics, left_out


def _framework_plan(live: dict, definition: ScorecardDefinition | None) -> tuple[dict, list[list]]:
    """(the scoring of `live` with the metrics its scorecard groups give components that have none, the not-carried rows)."""
    fid, rows = live["framework_id"], []
    components = live["scoring"]["components"]
    if definition is None:
        return live["scoring"], rows
    ids = {c["id"] for c in components}
    types, taken = data_types(live["project_id"]), {m["field_id"] for c in components for m in c.get("metrics") or []}
    carried: dict[str, list[dict]] = {}
    for group in definition.groups:
        if group.id not in ids:
            rows.append(["framework", fid, group.id, "matches no component"])
            continue
        if next(c for c in components if c["id"] == group.id).get("metrics"):
            continue
        carried[group.id], left_out = _carried(group, types, taken)
        rows += [["framework", fid, item, reason] for item, reason in left_out]
    scoring = {**live["scoring"], "components": [{**c, "metrics": carried.get(c["id"]) or c.get("metrics") or []} for c in components]}
    return scoring, rows


def _bare(scoring: dict) -> dict:
    """The components of a draft that have no metrics (to remove before submit) and the weights the rest must get to
    add up to 100 without moving a score."""
    kept = [c for c in scoring["components"] if c.get("metrics")]
    total = sum(c["weight"] for c in kept)
    return {"bare": [c["name"] for c in scoring["components"] if not c.get("metrics")],
            "weights": {c["name"]: round(c["weight"] * 100 / total, 2) for c in kept} if total else {}}


def _scorecard_of(project_id: str) -> ScorecardDefinition | None:
    try:
        return latest_ratified(project_id)[2]
    except (Conflict, ValidationError):
        return None


def _result(detail: dict | None) -> list:
    return [None, None] if detail is None else [detail["final_score"], detail["grade"]]


def _frameworks(store: FrameworkStore) -> tuple[list[list], list[list], dict[str, dict], list[dict]]:
    """(diff rows, not-carried rows, project id -> {issuer ref -> converted grade}, the drafts to create)."""
    diff, not_carried, grades, drafts = [], [], {}, []
    for summary in store.list_latest():
        fid = summary["framework_id"]
        versions = store.versions(fid)
        live = next((v for v in reversed(versions) if v["status"] == "live"), None)
        if live is None:
            continue
        for open_ in (v for v in versions if v["status"] in ("draft", "to_ratify")):
            not_carried.append(["framework", fid, f"v{open_['version']}", "open version"])
            not_carried += [["framework", fid, f"v{open_['version']} {setting}", "setting not scored"]
                            for setting in unscored_settings(open_["scoring"])]
        scoring, rows = _framework_plan(live, _scorecard_of(live["project_id"]))
        not_carried += rows
        old = company_details(live)
        new = company_details({**live, "scoring": scoring}, scorecard_fallback=False)
        grades[live["project_id"]] = {ref: d["grade"] for ref, d in new.items()}
        diff += [["framework", fid, live["version"], d["company"], ref, *_result(d), *_result(new.get(ref))] for ref, d in old.items()]
        no_open = not any(v["status"] in ("draft", "to_ratify") for v in versions)
        if no_open and scoring != live["scoring"]:
            try:
                check_metrics(scoring, live["project_id"])
            except Invalid:
                not_carried.append(["framework", fid, "metrics", "setting not scored"])
                continue
            drafts.append({"framework_id": fid, "scoring": scoring, **_bare(scoring)})
    return diff, not_carried, grades, drafts


# --- ratings ----------------------------------------------------------------------------------------------------------


def _format2(stored: dict) -> tuple[dict | None, list[tuple[str, str]]]:
    """(the format-2 definition of a format-1 version or None, [(item, reason)] for what is left out or blocks it)."""
    definition = ScorecardDefinition.model_validate(stored)
    left_out = [(g.id, _UNSUPPORTED[g.normalisation]) for g in definition.groups if g.normalisation != "pct_of_max"]
    if any(not float(g.weight).is_integer() for g in definition.groups):
        left_out.append(("weights", "weights not whole"))
    if left_out:
        return None, left_out
    taken: set[str] = set()
    pillars = []
    for g in definition.groups:
        metrics, dropped = _carried(g, {i.id: "" for i in g.indicators}, taken)
        left_out += dropped
        pillars.append({"id": g.id, "name": g.id, "weight": g.weight,
                        "themes": [{"id": g.id, "name": g.id, "weight": 100, "metrics": metrics}]})
    raw = {"pillars": pillars, "rating_scale": definition.model_dump(mode="json")["rating_scale"]}
    try:
        ratings._checked2(raw, for_save=True)  # noqa: SLF001 - the check the draft's save will run
    except Invalid as error:
        return None, [*left_out, ("definition", "weights not whole" if "whole numbers" in str(error) else "setting not scored")]
    return raw, left_out


def _rating_rows(rating: dict, version: dict, raw: dict | None) -> list[list]:
    old = {c["issuer_ref"]: c for c in ratings.results(rating["id"], version["version"])["companies"]}
    new = {}
    if raw is not None:
        defn = Definition2.model_validate(raw)
        new = {c["issuer_ref"]: c for c in ratings._rows2(defn, ratings._covered2(defn), False)}  # noqa: SLF001
    return [["rating", rating["id"], version["version"], c["company"], ref, c["score"], c["letter"],
             new.get(ref, {}).get("score"), new.get(ref, {}).get("letter")] for ref, c in old.items()]


def _ratings() -> tuple[list[list], list[list], list[dict]]:
    """(diff rows, not-carried rows, the format-2 drafts to create) of every rating whose latest ratified version is format 1."""
    diff, not_carried, drafts = [], [], []
    for rating in ratings.list_ratings():
        ratified = [v for v in rating["versions"] if v["status"] == "ratified"]
        if not ratified or "groups" not in ratified[-1]["definition"]:
            continue
        raw, left_out = _format2(ratified[-1]["definition"])
        not_carried += [["rating", rating["id"], item, reason] for item, reason in left_out]
        diff += _rating_rows(rating, ratified[-1], raw)
        if raw is None:
            continue
        if rating["versions"][-1]["status"] != "ratified":
            not_carried.append(["rating", rating["id"], f"v{rating['versions'][-1]['version']}", "open version"])
        else:
            drafts.append({"rating_id": rating["id"], "definition": raw})
    return diff, not_carried, drafts


# --- assessments and live grades ------------------------------------------------------------------------------------------


def _assessments(out: Path) -> list[list]:
    """Writes the export of every stored scorecard assessment; returns the overrides, which are not carried."""
    (out / "assessments").mkdir(parents=True, exist_ok=True)
    not_carried = []
    with tx() as session:
        found = [(s.project_id, s.assessment_id) for s in session.scalars(select(AssessmentSnapshotModel))]
        for row in session.scalars(select(AssessmentIssuerScoreModel)):
            not_carried += [["assessment", row.assessment_id, f"{row.issuer_ref} {p['status']} {p['letter_rating']}", "override not carried"]
                            for p in (row.override or {}).get("proposals", [])]
    for project_id, assessment_id in found:
        (out / "assessments" / f"{assessment_id}.csv").write_text(export_csv(project_id, assessment_id), encoding="utf-8")
    return not_carried


def _live_grades(converted: dict[str, dict]) -> list[list]:
    """Per issuer its latest handoff: the grade StewardIQ shows, where it came from, and the converted framework grade."""
    latest: dict[str, tuple[str, dict]] = {}
    for row in _grade_rows(None):
        if row.kind == GRADES:
            latest.update({ref: (row.project_id, g) for ref, g in row.payload["grades"].items()})
    return [[ref, g["grade"], g["scorecard_id"], converted.get(project_id, {}).get(ref)] for ref, (project_id, g) in latest.items()]


# --- the command ------------------------------------------------------------------------------------------------------------


def _create_drafts(store: FrameworkStore, framework_drafts: list[dict], rating_drafts: list[dict], author: str) -> None:
    user = Principal(user_id=author, name=author, role="analyst")
    for draft in framework_drafts:
        version = store.new_version(draft["framework_id"], user)["version"]
        store.edit(draft["framework_id"], version, {"scoring": draft["scoring"]}, user, lambda *_: True)
    for draft in rating_drafts:
        ratings.new_version(draft["rating_id"], {"definition": draft["definition"]}, author)


def run(out: Path, apply: bool = False, author: str | None = None) -> dict:
    """Writes the report into `out`; with `apply`, creates the drafts as `author`. Returns the number of rows per file,
    `bare`: per framework draft the components without metrics (remove them or give them some before submit) and the
    weights the others then need, and `rounded`: the rows that move by 0.1 with the same grade."""
    if apply and not author:
        raise ValueError("--apply needs --author.")
    store = FrameworkStore(get_settings().postgres_dsn)
    out.mkdir(parents=True, exist_ok=True)
    fw_diff, fw_not, converted, fw_drafts = _frameworks(store)
    rt_diff, rt_not, rt_drafts = _ratings()
    not_carried = [*fw_not, *rt_not, *_assessments(out)]
    live = _live_grades(converted)
    _write(out / "diff.csv", DIFF_HEADER, [*fw_diff, *rt_diff])
    _write(out / "not_carried.csv", NOT_CARRIED_HEADER, not_carried)
    _write(out / "live_grades.csv", LIVE_HEADER, live)
    if apply:
        _create_drafts(store, fw_drafts, rt_drafts, author)
    return {"diff": len(fw_diff) + len(rt_diff), "not_carried": len(not_carried), "live_grades": len(live),
            "framework_drafts": len(fw_drafts) if apply else 0, "rating_drafts": len(rt_drafts) if apply else 0,
            "bare": {d["framework_id"]: d for d in fw_drafts if d["bare"]} if apply else {},
            "rounded": sum(1 for r in [*fw_diff, *rt_diff] if r[5] is not None and r[7] is not None and r[6] == r[8]
                           and 0 < abs(r[5] - r[7]) <= 0.15)}



