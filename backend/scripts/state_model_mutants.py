#!/usr/bin/env python3
"""Plants one bug at a time in a copy of backend/ and checks that the state-model tests catch it (spec state-model-tests).

A rule counts only once it has caught a bug. For each entry of BUGS the script copies backend/ to a temporary
folder (the working tree is never touched), applies the one text edit there, and runs the named test file against
the copy. Prints one line per bug: `<id>: caught`, `<id>: missed`, `<id>: skipped (known broken)` or `<id>: bad find`.

Usage (from backend/, with ARP_TEST_POSTGRES_DSN set): python scripts/state_model_mutants.py [--only B2]
Exit code: 0 when nothing is missed, 1 when a bug is missed, 2 when a `find` does not occur exactly once.
`--only <id>` plants only the bugs of one rule (`B2`) or one bug (`B2-1`): what a builder runs after adding a rule.
`--stale` plants nothing: it prints `<model>: stale (<files>)` for each model whose COVERS files changed since its
SYNC commit (exit 1), else `<model>: in sync`.
"""

import argparse
import ast
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
BATCH, REVIEW, PLAN, RUN_REVIEW, PROFILE, CODES, DRAFT, VOTE, SHADOW = (
    f"tests/state_models/test_{name}.py"
    for name in (
        "batch_runs", "review_item", "plan_steps", "run_review_suggestions", "profile_tests",
        "theme_node_codes", "schema_draft", "vote_recommendation", "vote_shadow",
    )
)
DRIVER_LINKS, DRIVERS = "tests/state_models/test_driver_links.py", "arp/domains/rd_lab/drivers.py"
WORKSPACE, WS_STORE = "tests/state_models/test_theme_workspace.py", "arp/domains/rd_lab/workspace_store.py"
ARGUS_FLOW, FLOWS = "tests/state_models/test_argus_flow.py", "arp/argus/flows.py"
JOB_MANAGER, JOBS = "arp/job_runtime/job_manager.py", "arp/job_runtime/jobs.py"
JOBM = "tests/state_models/test_jobs.py"
RR_STORE, RR_AGENT = "arp/run_review/store.py", "arp/run_review/agent.py"
REVIEW_STATE, DECIDE, EXECUTOR = "arp/core/review_state.py", "arp/review/decide.py", "arp/orchestration/plan_executor.py"
GRAPH_CODES, GRAPH_REVIEW = "arp/domains/rd_lab/theme_graph_codes.py", "arp/domains/rd_lab/theme_graph_review.py"
VOTE_FLOW = "arp/domains/stewardiq/vote_workflow.py"
VOTE_SEASON = "arp/domains/stewardiq/vote_season.py"
DRAFTS = "arp/extraction/schema_drafts.py"
VERSIONS_TEST, FIELDS = "tests/state_models/test_schema_versions.py", "arp/db/fields.py"
FORMULA_TEST, RULES = "tests/state_models/test_rule_formulas.py", "arp/schemas/rules.py"
WORKBENCH_TEST, WORKBENCH = "tests/state_models/test_workbench.py", "arp/domains/argus/projects/workbench.py"

PROFILE_TEST = "arp/argus_bench/profile_test.py"
POLICY_TEST, POLICIES = "tests/state_models/test_policy_versions.py", "arp/stewardship/config_store.py"
BACKTEST_TEST, BACKTESTS = "tests/state_models/test_backtests.py", "arp/stewardship/voting_backtest.py"
RELEASE_TEST, RELEASES = "tests/state_models/test_policy_release.py", "arp/stewardship/voting_policies.py"
GAP_TEST, GAPS = "tests/state_models/test_gap_searches.py", "arp/stewardship/voting_gaps.py"
ANALYSIS_TEST, ANALYSES = "tests/state_models/test_analyses.py", "arp/stewardship/voting_analysis.py"
REVIEWS_TEST, REVIEWS = "tests/state_models/test_vote_reviews.py", "arp/domains/stewardiq/vote_reviews.py"
TURNS, TURN_STORE = "tests/state_models/test_agent_turns.py", "arp/agent/router.py"
CALIBRATION_TEST, CALIBRATION = "tests/state_models/test_calibration.py", "arp/domains/argus/projects/calibration.py"
THEMES_TEST, THEMES = "tests/state_models/test_project_themes.py", "arp/domains/argus/projects/themes.py"
PROJECTS, PROJECT_STORE = "tests/state_models/test_argus_projects.py", "arp/domains/argus/projects/store.py"
COMPUTED_TEST, CANDIDATES, COMPUTED_INPUTS = (
    "tests/state_models/test_computed_fields.py", "arp/publish/candidates.py", "arp/core/computed_inputs.py")
RFP_TEST, RFP_STORE, RFP_ROUTER = "tests/state_models/test_rfp_project.py", "arp/rfp/store.py", "arp/api/routers/rfp.py"
CASE_STUDY, CASE_DOC = "tests/state_models/test_case_study.py", "arp/domains/stewardiq/case_studies/document.py"
RFP_DETECT = "arp/rfp/detect.py"
LIST_TEST, LISTS = "tests/state_models/test_engagement_list.py", "arp/domains/stewardiq/desk/lists.py"
STEPS_TEST, CONTACT_LOG = "tests/state_models/test_engagement_steps.py", "arp/domains/stewardiq/contact_log.py"
CHANGES_TEST, JOURNAL = "tests/state_models/test_data_changes.py", "arp/db/change_journal.py"
STATES_TEST, STATE_STEPS = "tests/state_models/test_data_states.py", "arp/domains/data_hub/states/steps.py"
DESK_ACTIONS, DESK_RESULTS = "arp/domains/stewardiq/desk/engagement_actions.py", "arp/domains/stewardiq/desk/engagement_results.py"

# One bug per line. `id` is "<rule id>-<n>": the rule that has to notice it.
# fmt: off
BUGS: list[dict] = [
    {"id": "B1-1", "file": JOBS, "find": "AND b.status IN ('queued', 'running')))", "replace": "AND b.status IN ('queued')))", "test": BATCH},
    {"id": "B2-1", "file": JOB_MANAGER, "find": "if manifest.cancel_requested:", "replace": "if False:", "test": BATCH},
    {"id": "B2-2", "file": JOB_MANAGER, "find": "if manifest.status == JobStatus.PENDING:", "replace": "if False:", "test": BATCH},
    {"id": "B3-1", "file": JOBS, "find": "b.batch_index < j.batch_index", "replace": "b.batch_index > j.batch_index", "test": BATCH},
    {"id": "B4-1", "file": JOB_MANAGER, "find": "if manifest.status == JobStatus.PENDING:", "replace": "if True:", "test": BATCH},
    {"id": "B5-1", "file": JOB_MANAGER, "find": "if manifest.cancel_requested:\n                manifest.status = JobStatus.CANCELLED", "replace": "if manifest.cancel_requested:\n                return", "test": BATCH},
    {"id": "B7-1", "file": "arp/job_runtime/batches.py", "find": "            jobs.finish_run(m.run_id)  # would ever read the request", "replace": "            pass", "test": BATCH},
    {"id": "B6-1", "file": JOB_MANAGER, "find": "elif manifest.cancel_requested and manifest.completed_count + manifest.failed_count < manifest.company_count:", "replace": "elif False:", "test": BATCH},
    {"id": "J1-1", "file": JOBS, "find": "WHERE j.status = 'queued' AND j.kind", "replace": "WHERE j.status IN ('queued', 'running') AND j.kind", "test": JOBM},
    {"id": "J2-1", "file": JOBS, "find": 'if run_id is not None and "uq_jobs_active_run" in str(exc):', "replace": "if False:", "test": JOBM},
    {"id": "J3-1", "file": JOBS, "find": "WHERE run_id = :run_id AND status = 'queued'\"),", "replace": "WHERE run_id = :run_id\"),", "test": JOBM},
    {"id": "J4-1", "file": JOBS, "find": "AND attempts < max_attempts", "replace": "AND attempts <= max_attempts", "test": JOBM},
    {"id": "J5-1", "file": JOBS, "find": "b.batch_index < j.batch_index", "replace": "false", "test": JOBM},
    {"id": "J6-1", "file": JOBS, "find": "WHERE j.status = 'queued' AND j.kind", "replace": "WHERE j.status NOT IN ('running', 'done', 'failed') AND j.kind", "test": JOBM},
    {"id": "J7-1", "file": JOBS, "find": "WHERE id = :id AND lease_owner = :owner AND status = 'running' RETURNING id", "replace": "WHERE id = :id AND status = 'running' RETURNING id", "test": JOBM},
    {"id": "J8-1", "file": JOBS, "find": "if kind.sweep is not None] + [sweep_runs]:", "replace": "if kind.sweep is not None] + []:", "test": JOBM},
    {"id": "R1-1", "file": REVIEW_STATE, "find": 's.state, s.effective, s.escalated = "final", row, False', "replace": 's.state, s.effective, s.escalated = "finalised", row, False', "test": REVIEW},
    {"id": "R2-1", "file": DECIDE, "find": 'raise DecisionError(409, "second review must be a different person")', "replace": "pass", "test": REVIEW},
    {"id": "R3-1", "file": REVIEW_STATE, "find": "ok = s.first is not None and agrees(s.first, row)", "replace": "ok = s.first is not None", "test": REVIEW},
    {"id": "R4-1", "file": REVIEW_STATE, "find": '("disagreed", None, row)', "replace": '("disagreed", s.first, row)', "test": REVIEW},
    {"id": "R5-1", "file": DECIDE, "find": "if not approver:", "replace": "if False:", "test": REVIEW},
    {"id": "R6-1", "file": DECIDE, "find": 'if s.state == "pending" and s.escalated and not approver:', "replace": "if False:", "test": REVIEW},
    {"id": "R7-1", "file": DECIDE, "find": 'return "second"', "replace": 's.second = {}; return "second"', "test": REVIEW},
    {"id": "R8-1", "file": REVIEW_STATE, "find": "            live.pop()", "replace": "            live.pop(0)", "test": REVIEW},
    {"id": "P1-1", "file": EXECUTOR, "find": 'store.set_status(plan_id, "done")', "replace": 'store.set_status(plan_id, "finished")', "test": PLAN},
    {"id": "P2-1", "file": EXECUTOR, "find": 'if same and old["status"] == "done":', "replace": "if False:", "test": PLAN},
    {"id": "P3-1", "file": EXECUTOR, "find": 'if same and old["status"] == "awaiting_review":', "replace": "if False:", "test": PLAN},
    {"id": "P4-1", "file": EXECUTOR, "find": '_STARTABLE = {"approved", "failed"}', "replace": '_STARTABLE = {"approved", "failed", "cancelled"}', "test": PLAN},
    {"id": "P5-1", "file": EXECUTOR, "find": 'if c["status"] == "awaiting_review":', "replace": "if False:", "test": PLAN},
    {"id": "PT1-1", "file": PROFILE_TEST, "find": 'if test.status != "running":', "replace": "if False:", "test": PROFILE},
    {"id": "PT2-1", "file": PROFILE_TEST, "find": 'if cur is not None and ProfileTest.model_validate(cur).status == "running":', "replace": "if False:", "test": PROFILE},
    {"id": "PT3-1", "file": PROFILE_TEST, "find": "if cur is None:\n                raise _Dropped", "replace": 'if cur is None:\n                cur = {"profile": name, "status": "running", "started_at": started_at}', "test": PROFILE},
    {"id": "PT4-1", "file": PROFILE_TEST, "find": 'INTERRUPTED = "The test was interrupted."', "replace": 'INTERRUPTED = "interrupted"', "test": PROFILE},
    {"id": "PT4-2", "file": PROFILE_TEST, "find": 'if cur is not None and ProfileTest.model_validate(cur).status == "running":', "replace": 'if cur is not None and ProfileTest.model_validate(cur).status != "failed":', "test": PROFILE},
    {"id": "PT5-1", "file": PROFILE_TEST, "find": "if test.started_at != started_at:", "replace": "if False:", "test": PROFILE},
    {"id": "PT5-2", "file": PROFILE_TEST, "find": '"status": "failed" if error else "done"', "replace": '"status": "done"', "test": PROFILE},
    {"id": "PJ1-1", "file": PROJECT_STORE, "find": "        if changed:\n            row.rev += 1", "replace": "        if True:\n            row.rev += 1", "test": PROJECTS},
    {"id": "PJ1-2", "file": PROJECT_STORE, "find": "            changed |= settings != _project(row).settings.model_dump(mode=\"json\")\n", "replace": "", "test": PROJECTS},
    {"id": "PJ1-3", "file": PROJECT_STORE, "find": "            changed |= rules != row.review\n", "replace": "", "test": PROJECTS},
    {"id": "T1-3", "file": THEMES, "find": "if s.kind != \"theme\" or s.id not in others],\n", "replace": "],\n", "test": THEMES_TEST},
    {"id": "T1-4", "file": THEMES, "find": "t for t in stored.themes_taken if t not in others", "replace": "t for t in stored.themes_taken", "test": THEMES_TEST},
    {"id": "P7-1", "file": JOBS, "find": 'if "uq_jobs_active_plan" in str(exc):', "replace": "if False:", "test": PLAN},
    {"id": "P6-1", "file": EXECUTOR, "find": "    except _AwaitingReview:\n        return \"awaiting_review\"", "replace": "    except _AwaitingReview:\n        store.set_status(plan_id, \"done\")\n        return \"awaiting_review\"", "test": PLAN},
    {"id": "V1-1", "file": VOTE_FLOW, "find": '    if rec["status"] == "approved":\n        raise VoteRefused(409, FINAL)\n    if direction not in DIRECTIONS:', "replace": "    if direction not in DIRECTIONS:", "test": VOTE},
    {"id": "V1-2", "file": VOTE_FLOW, "find": 'if existing and existing["status"] == "approved":', "replace": "if False:", "test": VOTE},
    {"id": "V2-1", "file": VOTE_FLOW, "find": 'authors = [rec["evaluated_by"] or "", rec["override_by"] or ""]', "replace": 'authors = [rec["override_by"] or ""]', "test": VOTE},
    {"id": "V2-2", "file": VOTE_FLOW, "find": 'authors = [rec["evaluated_by"] or "", rec["override_by"] or ""]', "replace": 'authors = [rec["evaluated_by"] or ""]', "test": VOTE},
    {"id": "V3-1", "file": VOTE_FLOW, "find": '"prev_hash": prev["hash"] if prev else GENESIS', "replace": '"prev_hash": GENESIS', "test": VOTE},
    {"id": "V3-2", "file": VOTE_FLOW, "find": 'return {**event, "hash": event_digest(event)}', "replace": 'return {**event, "hash": event_digest({**event, "actor": "x"})}', "test": VOTE},
    {"id": "V4-1", "file": VOTE_FLOW, "find": 'if existing and existing["status"] == "override_requested":', "replace": "if False:", "test": VOTE},
    {"id": "V5-1", "file": VOTE_FLOW, "find": '    if rec["status"] == "refer":\n        raise VoteRefused(409, "A refer recommendation needs an override first")\n', "replace": "", "test": VOTE},
    {"id": "V6-1", "file": VOTE_FLOW, "find": 'if existing and all(existing[k] == v for k, v in fresh.items()):', "replace": "if False:", "test": VOTE},
    {"id": "V7-1", "file": VOTE_FLOW, "find": 'for k in ("status", "final_direction", "override_by", "override_reason")', "replace": 'for k in ("status", "override_by", "override_reason")', "test": VOTE},
    {"id": "V7-2", "file": VOTE_FLOW, "find": 'or rec["override_by"] != actor:', "replace": ":", "test": VOTE},
    {"id": "F1-1", "file": VOTE_SEASON, "find": '    if is_frozen(latest):\n        raise VoteRefused(409, "Meeting is frozen")', "replace": '    if False:\n        raise VoteRefused(409, "Meeting is frozen")', "test": SHADOW},
    {"id": "F1-2", "file": VOTE_SEASON, "find": '"sha256": snapshot_sha256(snapshot),', "replace": '"sha256": snapshot_sha256(snapshot[:-1]),', "test": SHADOW},
    {"id": "F1-3", "file": VOTE_SEASON, "find": 'return {**latest, "reopened_at": now,', "replace": 'return {**latest, "snapshot": [], "reopened_at": now,', "test": SHADOW},
    {"id": "F1-4", "file": VOTE_SEASON, "find": '    if not is_frozen(latest):\n        raise VoteRefused(409, "Meeting is not frozen")', "replace": '    if latest is None:\n        raise VoteRefused(409, "Meeting is not frozen")', "test": SHADOW},
    {"id": "F1-5", "file": VOTE_SEASON, "find": '    if is_frozen(latest):\n        raise VoteRefused(409, "Meeting is already frozen")', "replace": '    if False:\n        raise VoteRefused(409, "Meeting is already frozen")', "test": SHADOW},
    {"id": "F2-1", "file": VOTE_SEASON, "find": '    if row["decided_class"]:\n        raise VoteRefused(409, "Disagreement class already decided")', "replace": "", "test": SHADOW},
    {"id": "F3-1", "file": VOTE_SEASON, "find": 'authors=[row["proposed_by"]] if row else []', "replace": "authors=[]", "test": SHADOW},
    {"id": "F4-1", "file": VOTE_SEASON, "find": '"version": latest["version"] + 1 if latest else 1,', "replace": '"version": latest["version"] if latest else 1,', "test": SHADOW},
    {"id": "TW1-1", "file": WS_STORE, "find": "return ThemeWorkspace.model_validate(raw)", "replace": 'return ThemeWorkspace.model_validate({**raw, "thesis_text": ""})', "test": WORKSPACE},
    {"id": "TW2-1", "file": WS_STORE, "find": "if current_version != update.expected_version:", "replace": "if False:", "test": WORKSPACE},
    {"id": "TW3-1", "file": WS_STORE, "find": "version=current_version + 1,", "replace": "version=1,", "test": WORKSPACE},
    {"id": "TW4-1", "file": WS_STORE, "find": "raw = self._repo.get(taxonomy_id)", "replace": 'raw = self._repo.get(taxonomy_id) or self._repo.get(taxonomy_id.replace("tax_b", "tax_a"))', "test": WORKSPACE},
    {"id": "TW5-1", "file": WS_STORE, "find": 'update.model_dump(exclude={"expected_version"})', "replace": 'update.model_dump(exclude={"expected_version", "scope_overrides"})', "test": WORKSPACE},
    {"id": "AF1-1", "file": FLOWS, "find": '            return flow.model_dump(mode="json")\n\n        try:', "replace": '            return flow.model_dump(mode="json", exclude={"decisions"})\n\n        try:', "test": ARGUS_FLOW},
    {"id": "AF2-1", "file": FLOWS, "find": "return not (flow.run_id or in_use)", "replace": "return not in_use", "test": ARGUS_FLOW},
    {"id": "AF3-1", "file": FLOWS, "find": "in_use = flow.companies or flow.step > 1 if only_empty else is_starting(flow)", "replace": "in_use = False if only_empty else is_starting(flow)", "test": ARGUS_FLOW},
    {"id": "AF4-1", "file": FLOWS, "find": "return flow.starting and datetime.now(UTC) - began < timedelta(seconds=60)", "replace": "return flow.starting", "test": ARGUS_FLOW},
    {"id": "AF5-1", "file": FLOWS, "find": "if payload is None:\n                raise _NoSuchFlow", "replace": 'if payload is None:\n                payload = {"flow_id": key, "created_at": now_iso(), "updated_at": now_iso(), "started_by": "x", "started_by_name": "x"}', "test": ARGUS_FLOW},
    {"id": "AF6-1", "file": FLOWS, "find": "return self._repo.delete_if(key, may_go)", "replace": "return self._repo.exists(key) and may_go(self._repo.get(key))", "test": ARGUS_FLOW},
    {"id": "RS1-1", "file": RR_STORE, "find": 'if hit.state != "open":', "replace": "if False:", "test": RUN_REVIEW},
    {"id": "RS2-1", "file": RR_AGENT, "find": "MAX_SUGGESTIONS = 5", "replace": "MAX_SUGGESTIONS = 6", "test": RUN_REVIEW},
    {"id": "RS3-1", "file": RR_STORE, "find": 'if current is not None and StoredReview.model_validate(current).status == "running":', "replace": 'if current is not None and StoredReview.model_validate(current).status == "never":', "test": RUN_REVIEW},
    {"id": "RS4-1", "file": RR_STORE, "find": '"status": "failed", "error": INTERRUPTED, "finished_at": now_iso()', "replace": '"status": "running", "error": INTERRUPTED, "finished_at": now_iso()', "test": RUN_REVIEW},
    {"id": "C1-1", "file": GRAPH_REVIEW, "find": 'if status == "rejected" or status == _RESULT_STATUS[decision]:', "replace": "if status == _RESULT_STATUS[decision]:", "test": CODES},
    {"id": "C2-1", "file": GRAPH_CODES, "find": "            elif key in linked:", "replace": "            elif False:", "test": CODES},
    {"id": "C3-1", "file": GRAPH_CODES, "find": "if own and not approves_own:", "replace": "if False:", "test": CODES},
    {"id": "D1-1", "file": GRAPH_REVIEW, "find": 'if status == "rejected" or status == _RESULT_STATUS[decision]:', "replace": "if status == _RESULT_STATUS[decision]:", "test": DRIVER_LINKS},
    {"id": "D2-1", "file": DRIVERS, "find": '        if _live_link(session, driver_id, body):\n            raise Conflict("link exists")\n        session.add(row)\n        try:\n            session.flush()\n        except IntegrityError as e:  # the same link proposed a moment after our check\n            raise Conflict("link exists") from e\n', "replace": "        session.add(row)\n        session.flush()\n", "test": DRIVER_LINKS},
    {"id": "D3-1", "file": DRIVERS, "find": "if own and not approves_own:", "replace": "if False:", "test": DRIVER_LINKS},
    {"id": "SD1-1", "file": DRAFTS, "find": '"done": {"saved"}}', "replace": '"done": {"saved", "running"}}', "test": DRAFT},
    {"id": "SD3-1", "file": DRAFTS, "find": '"done": {"saved"}}', "replace": '"done": {"saved"}, "failed": {"done"}}', "test": DRAFT},
    {"id": "SD2-1", "file": DRAFTS, "find": '"done": {"saved"}}', "replace": '"done": {"saved"}, "failed": {"saved"}}', "test": DRAFT},
    {"id": "SV1-1", "file": FIELDS, "find": "replace = not latest.release_flag and not _used_by_a_run(s, latest)", "replace": "replace = not _used_by_a_run(s, latest)", "test": VERSIONS_TEST},
    {"id": "SV2-1", "file": FIELDS, "find": "replace = not latest.release_flag and not _used_by_a_run(s, latest)", "replace": "replace = not latest.release_flag", "test": VERSIONS_TEST},
    {"id": "F1-8", "file": FIELDS, "find": "if problem := schema.release_problem():", "replace": "if False:", "test": FORMULA_TEST},
    {"id": "F1-9", "file": RULES, "find": "if got != example.expect:", "replace": "if got == 'not_checked':", "test": FORMULA_TEST},
    {"id": "PV1-1", "file": POLICIES, "find": "select(func.max(Version.version)).where(Version.policy_id == policy_id)) or 0) + 1", "replace": "select(func.max(Version.version)).where(Version.policy_id == policy_id)) or 0) + 0", "test": POLICY_TEST},
    {"id": "PV2-1", "file": POLICIES, "find": ".order_by(Activation.id.desc()).limit(1)) or 0", "replace": ".order_by(Activation.id).limit(1)) or 0", "test": POLICY_TEST},
    {"id": "PV3-1", "file": POLICIES, "find": "if version > 0 and not approves_own and created_by.strip().lower() == approved_by.strip().lower():", "replace": "if False:", "test": POLICY_TEST},
    {"id": "PV4-1", "file": POLICIES, "find": "voting_rules_tests.gate_message(content) or voting_backtest.gate_message(self.dsn, version)", "replace": "voting_backtest.gate_message(self.dsn, version)", "test": POLICY_TEST},
    {"id": "PV5-1", "file": POLICIES, "find": "voting_rules_tests.gate_message(content) or voting_backtest.gate_message(self.dsn, version)", "replace": "voting_rules_tests.gate_message(content)", "test": POLICY_TEST},
    {"id": "PV5-2", "file": BACKTESTS, "find": 'if doc["status"] == "done" and total.get("items", 0) >= 1 and not total.get("conflicts"):', "replace": 'if doc["status"] == "done" and not total.get("conflicts"):', "test": POLICY_TEST},
    {"id": "PV5-3", "file": BACKTESTS, "find": 'if doc["status"] == "done" and total.get("items", 0) >= 1 and not total.get("conflicts"):', "replace": 'if doc["status"] == "done" and total.get("items", 0) >= 1:', "test": POLICY_TEST},
    {"id": "BT1-1", "file": BACKTESTS, "find": 'return _move(dsn, backtest_id, ("running",), {"status": "done", "result": result}, namespace)', "replace": 'return _move(dsn, backtest_id, ("running", "done"), {"status": "done", "result": result}, namespace)', "test": BACKTEST_TEST},
    {"id": "BT2-1", "file": BACKTESTS, "find": '_move(dsn, backtest_id, ("queued", "running"), {"status": "running"}, namespace)', "replace": '_move(dsn, backtest_id, ("queued", "running", "failed"), {"status": "running"}, namespace)', "test": BACKTEST_TEST},
    {"id": "VP1-1", "file": POLICIES, "find": "if refusal := voting_policies.gate_message(self.dsn, content, version):", "replace": "if refusal := None:", "test": RELEASE_TEST},
    {"id": "VP2-1", "file": RELEASES, "find": "    if not _releases(dsn).put_if_absent(str(version), {", "replace": "    if _releases(dsn).put(str(version), {", "test": RELEASE_TEST},
    {"id": "VP3-1", "file": RELEASES, "find": "not _releases(dsn).exists(str(version))", "replace": "not _releases(dsn).list_keys()", "test": RELEASE_TEST},
    {"id": "GF1-1", "file": GAPS, "find": 'if doc is not None and doc["status"] in ACTIVE:\n            raise AlreadyRunning', "replace": 'if False:\n            raise AlreadyRunning', "test": GAP_TEST},
    {"id": "GF1-2", "file": GAPS, "find": 'ACTIVE = ("queued", "running")', "replace": 'ACTIVE = ("queued",)', "test": GAP_TEST},
    {"id": "GF1-3", "file": GAPS, "find": '"results": old.get("results", {}), "documents": []', "replace": '"results": {}, "documents": []', "test": GAP_TEST},
    {"id": "AN1-1", "file": ANALYSES, "find": 'if doc is not None and doc["status"] in ACTIVE:\n            raise AlreadyRunning', "replace": 'if False:\n            raise AlreadyRunning', "test": ANALYSIS_TEST},
    {"id": "AN1-2", "file": ANALYSES, "find": 'ACTIVE = ("queued", "running")', "replace": 'ACTIVE = ("queued",)', "test": ANALYSIS_TEST},
    {"id": "AN1-3", "file": ANALYSES, "find": '"answers": last.get("answers", [])', "replace": '"answers": []', "test": ANALYSIS_TEST},
    {"id": "AN1-4", "file": ANALYSES, "find": '"model": last.get("model")', "replace": '"model": None', "test": ANALYSIS_TEST},
    {"id": "AN1-5", "file": ANALYSES, "find": '{"status": "failed", "error": error}', "replace": '{"status": "failed", "error": error, "finished_at": datetime.now(UTC).isoformat()}', "test": ANALYSIS_TEST},
    {"id": "VR1-1", "file": REVIEWS, "find": '    confirmed = given["cause"] is None and given["direction"] == rec.policy_direction\n', "replace": '    confirmed = given["cause"] is None and given["direction"] == rec.policy_direction\n    rec.policy_direction = given["direction"]\n', "test": REVIEWS_TEST},
    {"id": "VR2-1", "file": REVIEWS, "find": 'if current["status"] != expected:', "replace": "if False:", "test": REVIEWS_TEST},
    {"id": "VR2-2", "file": REVIEWS, "find": '        _set_status(dsn, item_id, status, "new")\n', "replace": "", "test": REVIEWS_TEST},
    {"id": "VR3-1", "file": REVIEWS, "find": '"current": rating, "history": _all(doc)}', "replace": '"current": rating, "history": []}', "test": REVIEWS_TEST},
    {"id": "T1-1", "file": TURN_STORE, "find": ', Turn.body["status"].astext == "running")\n', "replace": ")\n", "test": TURNS},
    {"id": "T2-1", "file": TURN_STORE, "find": '"AND t.created_at < now() - make_interval(mins => :age) "', "replace": '"AND t.created_at > now() - make_interval(mins => :age) "', "test": TURNS},
    {"id": "T2-2", "file": TURN_STORE, "find": "t.body->>'route' IN ({routes})", "replace": "t.body->>'route' NOT IN ({routes})", "test": TURNS},
    {"id": "W1-1", "file": WORKBENCH, "find": '    if _status(doc, run_store) != "done":', "replace": "    if False:", "test": WORKBENCH_TEST},
    {"id": "W1-2", "file": WORKBENCH, "find": 'if not equals_candidate(p) and p.rev != doc["project_rev"]:', "replace": "if False:", "test": WORKBENCH_TEST},
    {"id": "W1-3", "file": WORKBENCH, "find": 'if not equals_candidate(p) and p.rev != doc["project_rev"]:', "replace": 'if p.rev != doc["project_rev"]:', "test": WORKBENCH_TEST},
    {"id": "K2-1", "file": CALIBRATION, "find": '               and not has_active_job(dsn, KIND, "calibration_id", cid))', "replace": "               and True)", "test": CALIBRATION_TEST},
    {"id": "K2-2", "file": CALIBRATION, "find": 'datetime.fromisoformat(doc["started_at"]) < cutoff', "replace": 'datetime.fromisoformat(doc["started_at"]) > cutoff', "test": CALIBRATION_TEST},
    {"id": "K1-1", "file": CALIBRATION, "find": '    cid = new_id("cal")\n', "replace": '    cid = new_id("cal")\n    store.update_project(project_id, "x", review=store.ReviewRules(sample_pct=1))\n', "test": CALIBRATION_TEST},
    {"id": "C1-1", "file": CANDIDATES, "find": 'if f.get("computed_used") and changed_inputs(input_item_key(row["issuer_key"]), f["computed_used"], decisions):', "replace": "if False:", "test": COMPUTED_TEST},
    {"id": "C1-2", "file": COMPUTED_INPUTS, "find": 'if kind == "reject":', "replace": "if False:", "test": COMPUTED_TEST},
    {"id": "C1-3", "file": COMPUTED_INPUTS, "find": 'not same_value(edit["value"], u.get("value"))', "replace": "False", "test": COMPUTED_TEST},
    {"id": "C1x-1", "file": COMPUTED_INPUTS, "find": 'not same_value(edit["value"], u.get("value"))', "replace": "True", "test": COMPUTED_TEST},
    {"id": "F1-6", "file": RFP_STORE, "find": "if q is not None and q.status == DRAFTED and (q.answer, q.flags) == read:", "replace": "if q is not None:", "test": RFP_TEST},
    {"id": "F1-7", "file": RFP_STORE, "find": "for q in s.scalars(_of_project(project_id, NO_SOURCE, only_ids).with_for_update()):", "replace": "for q in s.scalars(select(m.RfpQuestion).where(m.RfpQuestion.project_id == project_id)):", "test": RFP_TEST},
    {"id": "F2-3", "file": RFP_STORE, "find": "        except Exception:  # noqa: BLE001 - the answer and its flag stay\n            return", "replace": "        except Exception:  # noqa: BLE001\n            found = type(\"Found\", (), {\"unsupported\": [], \"unanswered\": []})()", "test": RFP_TEST},
    {"id": "F2-4", "file": RFP_ROUTER, "find": "        q.status = LEFT_BLANK\n", "replace": "        q.status = LEFT_BLANK\n        q.flags = []\n", "test": RFP_TEST},
    {"id": "C1-1", "file": CASE_DOC, "find": '    out["released"][slot_of(anonymous)] = None', "replace": '    out["released"] = dict.fromkeys(SLOTS)', "test": CASE_STUDY},
    {"id": "C1-2", "file": CASE_DOC, "find": '    out["version"] += 1\n    return out', "replace": '    out["version"] += 1\n    out["released"] = dict.fromkeys(SLOTS)\n    return out', "test": CASE_STUDY},
    {"id": "C2-1", "file": CASE_DOC, "find": "check_approval(authors=authors(doc),", "replace": "check_approval(authors=[],", "test": CASE_STUDY},
    {"id": "C2-2", "file": CASE_DOC, "find": '([doc["figure"]["authors"]] if doc["figure"] else [])', "replace": "[]", "test": CASE_STUDY},
    {"id": "C2-3", "file": CASE_DOC, "find": "return people if user in people else [*people, user]", "replace": "return people if people else [user]", "test": CASE_STUDY},
    {"id": "F3-2", "file": RFP_DETECT, "find": "            return [q for q in out.questions if q.location in own or q.location not in layout.order]", "replace": "            return list(out.questions)", "test": RFP_TEST},
    {"id": "F3-3", "file": RFP_DETECT, "find": "if not_read and not_read[-1][1] == a else", "replace": "if not_read else", "test": RFP_TEST},
    {"id": "F3-4", "file": RFP_DETECT, "find": "if q.location in kept or q.location in taken or q.answer_location in taken:", "replace": "if q.location in kept or q.location in taken:", "test": RFP_TEST},
    {"id": "F3-5", "file": RFP_STORE, "find": "only_ids=added_ids if only_new else None, notes=notes)", "replace": "only_ids=None, notes=notes)", "test": RFP_TEST},
    {"id": "F3-6", "file": RFP_STORE, "find": "ranges = [(r[\"first\"], r[\"last\"]) for r in notes.get().get(\"not_checked\", [])] or None", "replace": "ranges = None", "test": RFP_TEST},
    {"id": "E1-1", "file": CONTACT_LOG, "find": "return max(current, reached, key=MILESTONE_ORDER.index)", "replace": "return reached", "test": STEPS_TEST},
    {"id": "E2-1", "file": CONTACT_LOG, "find": "MilestoneStage.RESPONSE_RECEIVED if answered else MilestoneStage.CONTACTED", "replace": "MilestoneStage.RESPONSE_RECEIVED", "test": STEPS_TEST},
    {"id": "E3-1", "file": CONTACT_LOG, "find": "if not store.is_open(company_id, engagement_id):", "replace": "if False:", "test": STEPS_TEST},
    {"id": "E4-1", "file": CONTACT_LOG, "find": "    with store.lock(company_id):\n        before =", "replace": "    store.set_next_step(company_id, engagement_id, body.title, None) if body.next_step else None\n    with store.lock(company_id):\n        before =", "test": STEPS_TEST},
    {"id": "E5-1", "file": DESK_ACTIONS, "find": "if taken and _LADDER.index(body.step) <=", "replace": "if False and _LADDER.index(body.step) <=", "test": STEPS_TEST},
    {"id": "E6-1", "file": DESK_ACTIONS, "find": "if (engagement.row.status in OPEN_ENGAGEMENT) == closed:", "replace": "if False:", "test": STEPS_TEST},
    {"id": "E7-1", "file": DESK_ACTIONS, "find": '"state": "waiting", "check": None}', "replace": '"state": (e.details.get("joint") or {}).get("state", "waiting"), "check": None}', "test": STEPS_TEST},
    {"id": "E8-1", "file": DESK_RESULTS, "find": 'if promise["status"] not in OPEN_COMMITMENT:', "replace": "if False:", "test": STEPS_TEST},
    {"id": "L1-1", "file": LISTS, "find": "    if not entry.individual_theme:", "replace": "    if False:", "test": LIST_TEST},
    {"id": "L2-1", "file": LISTS, "find": "    elif also:", "replace": "    elif False:", "test": LIST_TEST},
    {"id": "L2-2", "file": LISTS, "find": "    if entry.not_engaged_reason == change.reason:", "replace": "    if False:", "test": LIST_TEST},
    {"id": "L3-1", "file": LISTS, "find": "            if lst.version != version:", "replace": "            if False:", "test": LIST_TEST},
    {"id": "J1-2", "file": "arp/db/companies.py", "find": "    moved = move_rows(session, keep, drop)", "replace": "    moved = Counter()", "test": CHANGES_TEST},
    {"id": "J2-2", "file": JOURNAL, "find": "if change.undone_at is not None:", "replace": "if False:", "test": CHANGES_TEST},
    {"id": "J3-2", "file": JOURNAL, "find": "            _insert_again(session, table, ids)", "replace": "            pass", "test": CHANGES_TEST},
    {"id": "DS1-1", "file": STATE_STEPS, "find": '        state = _in(session, state_id, "collecting")\n        _refuse_while_sent(session)', "replace": '        state = _in(session, state_id, "collecting")', "test": STATES_TEST},
    {"id": "DS2-1", "file": STATE_STEPS, "find": "undo(session, state.change_id, by, keep_inserted=KEPT)", "replace": "pass", "test": STATES_TEST},
    {"id": "DS3-1", "file": "arp/domains/data_hub/states/loads.py", "find": '        raise Refused(f"{name} is already sent. Take it back first.")', "replace": "        return load, state", "test": STATES_TEST},
    {"id": "DS4-1", "file": STATE_STEPS, "find": "if author and author.user_id == by.user_id and not by.approves_own:", "replace": "if False:", "test": STATES_TEST},
    {"id": "DS5-1", "file": STATE_STEPS, "find": "    if points.stopping:", "replace": "    if False:", "test": STATES_TEST},
    {"id": "DS6-1", "file": STATE_STEPS, "find": 'state = _in(session, state_id, "waiting", "scheduled", "failed")', "replace": 'state = _in(session, state_id, "waiting", "scheduled")', "test": STATES_TEST},
    {"id": "DS7-1", "file": STATE_STEPS, "find": '        if state.status == "applying":', "replace": "        if False:", "test": STATES_TEST},
]
# fmt: on


def constant(test_file: str, name: str, default=None):
    """A module-level constant of the test file (KNOWN_BROKEN, COVERS, SYNC), read without importing it."""
    for node in ast.parse((BACKEND / test_file).read_text()).body:
        target = node.target if isinstance(node, ast.AnnAssign) else node.targets[0] if isinstance(node, ast.Assign) else None
        if getattr(target, "id", None) == name:
            return ast.literal_eval(node.value)
    return default


def known_broken(test_file: str) -> dict[str, str]:
    return constant(test_file, "KNOWN_BROKEN", {})


def stale() -> int:
    found = False
    for model in (BATCH, JOBM, REVIEW, PLAN, RUN_REVIEW, PROFILE, CODES, DRAFT, VOTE, SHADOW, DRIVER_LINKS, WORKSPACE, ARGUS_FLOW, POLICY_TEST, BACKTEST_TEST, RELEASE_TEST, GAP_TEST, ANALYSIS_TEST, REVIEWS_TEST, TURNS, PROJECTS, THEMES_TEST, WORKBENCH_TEST, CALIBRATION_TEST, COMPUTED_TEST, CASE_STUDY, RFP_TEST, VERSIONS_TEST, FORMULA_TEST, STEPS_TEST, LIST_TEST, CHANGES_TEST, STATES_TEST):
        sync, covers = constant(model, "SYNC"), constant(model, "COVERS", ())
        log = ["git", "log", "--name-only", "--format=", f"{sync}..HEAD", "--", *covers]
        run = subprocess.run(log, cwd=BACKEND, capture_output=True, text=True)
        if run.returncode:
            print(f"{Path(model).stem}: SYNC {sync} is not in this clone's history (fetch with full depth)")
            return 2
        changed = sorted(set(run.stdout.split()))
        found |= bool(changed)
        print(f"{Path(model).stem}: " + (f"stale ({', '.join(changed)})" if changed else "in sync"))
    return 1 if found else 0


def check_finds() -> bool:
    ok = True
    for bug in BUGS:
        if (BACKEND / bug["file"]).read_text().count(bug["find"]) != 1:
            print(f"{bug['id']}: bad find")
            ok = False
    return ok


def run_bug(bug: dict) -> str:
    rule_id = bug["id"].split("-")[0]
    if rule_id in known_broken(bug["test"]):
        return "skipped (known broken)"
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "backend"
        shutil.copytree(BACKEND, copy, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "*.egg-info"))
        target = copy / bug["file"]
        target.write_text(target.read_text().replace(bug["find"], bug["replace"]))
        env = {**os.environ, "PYTHONPATH": str(copy), "PYTHONDONTWRITEBYTECODE": "1"}
        run = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", bug["test"]],
            cwd=copy, env=env, capture_output=True, text=True,
        )
    return "caught" if run.returncode != 0 and f"AssertionError: {rule_id}:" in run.stdout + run.stderr else "missed"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", help="a rule id (B2) or bug id (B2-1)")
    parser.add_argument("--stale", action="store_true")
    args = parser.parse_args()
    if args.stale:
        return stale()
    if not check_finds():
        return 2
    bugs = [b for b in BUGS if not args.only or args.only in (b["id"], b["id"].split("-")[0])]
    if not bugs:
        print(f"{args.only}: no such bug")
        return 2
    results = []
    for bug in bugs:
        results.append(run_bug(bug))
        print(f"{bug['id']}: {results[-1]}", flush=True)
    return 1 if "missed" in results else 0


if __name__ == "__main__":
    sys.exit(main())
