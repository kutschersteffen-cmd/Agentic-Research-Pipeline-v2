"""The versions of an extraction schema (spec schema-workbench-a SV1, SV2; spec schema-template SV3): saved as a new version, saved over a draft,
released and used by runs, in any order. The real SchemaRegistry runs on Postgres."""

from __future__ import annotations

import contextlib
import uuid

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test

from arp.db.fields import FieldVersionError, ReleaseRefused, SchemaRegistry
from arp.db.runs import RunStore
from arp.job_runtime.job_manager import JobManager
from arp.schemas.datapoints import DataPointSchema, FieldDefinition
from arp.schemas.schema_template import open_entries
from tests.schema_filled import filled

# rule id -> GitHub issue URL of a rule found broken on main; a rule listed here is not asserted.
KNOWN_BROKEN: dict[str, str] = {}

# The production files this model checks (from backend/) and the commit they were last read against.
# `python scripts/state_model_mutants.py --stale` names the models whose files changed since SYNC: read the change,
# add a rule for any new transition, then set SYNC to that commit.
COVERS = ("arp/db/fields.py", "arp/db/schema_versions.py")
SYNC = "038f926f"

TEXTS = st.sampled_from(["one", "two", "three"])


def _content(schema: DataPointSchema) -> tuple:
    return schema.name, [(f.field_id, f.extraction_instructions) for f in schema.fields]


class VersionsMachine(RuleBasedStateMachine):
    def __init__(self, dsn, runs_dir) -> None:
        super().__init__()
        self.registry, self.jobs = SchemaRegistry(dsn), JobManager(RunStore(dsn, runs_dir))
        self.schema_id = f"sch_{uuid.uuid4().hex}"
        self.registry.save(self.content("one", "one"))
        self.released: dict[int, tuple] = {}  # version -> its content at release
        self.used: dict[int, tuple] = {}  # version -> its content when its first run started

    def content(self, name: str, text: str) -> DataPointSchema:
        field = FieldDefinition(field_id=f"{self.schema_id}_f", name="F", description="d", data_type="string", extraction_instructions=text)
        return DataPointSchema(schema_id=self.schema_id, name=name, fields=[field])

    @rule(name=TEXTS, text=TEXTS)
    def save(self, name, text):
        with contextlib.suppress(FieldVersionError):  # the browser raises the field version; a caller that does not is refused
            self.registry.save(self.content(name, text))

    @rule(name=TEXTS, text=TEXTS)
    def save_draft(self, name, text):
        self.save_draft_of(self.content(name, text))

    def save_draft_of(self, schema: DataPointSchema) -> None:
        self.registry.save_draft(self.registry.get(self.schema_id), schema)

    @rule(name=TEXTS, text=TEXTS)
    def release_then_edit(self, name, text):
        latest = self.registry.get(self.schema_id)
        self.registry.release(self.schema_id, latest.version, released_by="a")
        self.released.setdefault(latest.version, _content(latest))
        self.save_draft(name, text)

    @rule(name=TEXTS, text=TEXTS, full=st.booleans())
    def release_as_the_endpoint_does(self, name, text, full):
        schema = self.content(name, text)
        self.save_draft_of(filled(schema) if full else schema)
        latest = self.registry.get(self.schema_id)
        if latest.release_flag:
            return  # the same content is released already
        gaps = any(open_entries(f) for f in latest.fields)
        with contextlib.suppress(ReleaseRefused):
            self.registry.release(self.schema_id, latest.version, released_by="a", filled=True)
            self.released.setdefault(latest.version, _content(latest))
            assert not gaps or "SV3" in KNOWN_BROKEN, "SV3: the release endpoint never releases a version with gaps"

    @rule(name=TEXTS, text=TEXTS)
    def start_run_then_edit(self, name, text):
        latest = self.registry.get(self.schema_id)
        self.jobs.create_run("extraction", {"schema_version": f"{self.schema_id}:v{latest.version}", "trial": True}, 0)
        self.used.setdefault(latest.version, _content(latest))
        self.save_draft(name, text)

    def _unchanged(self, seen: dict[int, tuple]) -> bool:
        return all(_content(self.registry.get(self.schema_id, version)) == content for version, content in seen.items())

    @invariant()
    def released_versions_keep_their_content(self):
        assert self._unchanged(self.released) or "SV1" in KNOWN_BROKEN, "SV1: a released version changed"

    @invariant()
    def used_versions_keep_their_content(self):
        assert self._unchanged(self.used) or "SV2" in KNOWN_BROKEN, "SV2: a version a run used changed"


def test_schema_versions(pg, tmp_path):
    run_state_machine_as_test(lambda: VersionsMachine(pg, tmp_path / "runs"), settings=settings.get_profile("state-models"))
