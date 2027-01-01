"""The schema of a theme as a draft an analyst chooses the values of (spec theme-lab-draft-schema, slice 1).

The schema register holds what is on; the choice (`arp.db.schema_choice`) remembers what is on for all activities, what an
activity has for itself, and the fields that were switched off. Every change builds the whole schema again from the newest
stored one, so a Workbench edit is never lost and a released version never changes."""

from __future__ import annotations

from functools import cache
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from arp.db.fields import SchemaRegistry, SchemaVersionConflict, same_content
from arp.db.schema_choice import ChoiceDoc, ChoiceStore, CopiedFrom, SchemaChoice
from arp.domains.rd_lab.theme_builder import standard_rules
from arp.domains.rd_lab.theme_graph import Conflict, Invalid, NotFound
from arp.domains.rd_lab.theme_graph_schema import graph_facts, graph_words
from arp.research.taxonomy_schema import (
    GROUPS,
    ONLY_WITH_GRAPH,
    SCHEMA_ORDER,
    VALUE_OF,
    VALUES,
    ActivityFacts,
    applies,
    bump_changed_fields,
    generated_field,
    generated_fields,
    preset_keys,
    schema_id_for,
)
from arp.schemas.datapoints import DataPointSchema, FieldDefinition, FieldStatus
from arp.schemas.rules import rule_inputs, with_new_ids
from arp.schemas.schema_template import open_entries
from arp.schemas.taxonomy import Taxonomy, TaxonomyStatus
from arp.schemas.thematic import ActivityDefinition

NOT_APPROVED_YET = "The schema is not approved yet."
NOT_APPROVED = f"{NOT_APPROVED_YET} Open it on the Theme Machine and approve it."
FROM_A_SCHEMA = "The values come from a schema. Switch back to Theme Graph first."
CHANGED = "was changed since you opened it. Reload before saving."
OTHER_RULES = "The values come from another schema. It has its own rules."
Preset = Literal["recommended", "today", "all", "none"]


# --- what a draft is made of -----------------------------------------------------------------------------------------------


class Theme:
    """One approved theme version with what its graph says: the activities, their search words and their parts and materials."""

    def __init__(self, taxonomy: Taxonomy) -> None:
        if taxonomy.status != TaxonomyStatus.RATIFIED:
            raise Conflict("The theme is not approved yet.")
        self.taxonomy = taxonomy
        self.activities: list[ActivityDefinition] = taxonomy.theme.activities
        self.words = graph_words(taxonomy)
        self.facts = graph_facts(taxonomy)

    @property
    def schema_id(self) -> str:
        return schema_id_for(self.taxonomy.taxonomy_id, self.taxonomy.version)

    def field_id(self, activity_id: str, key: str) -> str:
        return f"{self.taxonomy.taxonomy_id}_{activity_id}_{key}"

    def applicable(self, activity: ActivityDefinition, key: str) -> bool:
        return applies(key, self.facts.get(activity.activity_id))

    def owner(self, field_id: str) -> tuple[ActivityDefinition, str] | None:
        """The activity a field belongs to (the longest activity id that fits) and the rest of its id; None for an "other value"."""
        found = [a for a in self.activities if field_id.startswith(f"{self.taxonomy.taxonomy_id}_{a.activity_id}_")]
        if not found:
            return None
        a = max(found, key=lambda x: len(x.activity_id))
        return a, field_id.removeprefix(f"{self.taxonomy.taxonomy_id}_{a.activity_id}_")

    def is_generated(self, field_id: str) -> bool:
        owned = self.owner(field_id)
        return owned is not None and owned[1] in SCHEMA_ORDER and self.applicable(owned[0], owned[1])

    @property
    def activity_ids(self) -> list[str]:
        return [a.activity_id for a in self.activities]

    def settle(self, before: list[FieldDefinition], after: list[FieldDefinition], *, add: bool = False) -> list[FieldDefinition]:
        """`after` with its standard rules in line with its values (see `standard_rules.settle`)."""
        return standard_rules.settle(self.taxonomy.taxonomy_id, self.activity_ids, before, after, add=add)

    def generated_now(self, field_id: str) -> tuple[str, FieldDefinition] | None:
        """(key, the field the code writes for it now) for a generated value, else None."""
        owned = self.owner(field_id)
        return (owned[1], self.generate(*owned)) if owned and self.is_generated(field_id) else None

    def generate(self, activity: ActivityDefinition, key: str) -> FieldDefinition:
        return generated_fields(
            activity, self.taxonomy.taxonomy_id, self.taxonomy.version, self.words.get(activity.activity_id),
            self.facts.get(activity.activity_id), {key})[0]


def effective(choice: SchemaChoice, activity_id: str, key: str) -> bool:
    return choice.activities.get(activity_id, {}).get(key, choice.all.get(key, False))


def infer_choice(theme: Theme, schema: DataPointSchema) -> SchemaChoice:
    """The choice of a schema that has none: a value is on for all if some activity has its field; an activity that differs says so."""
    ids = {f.field_id for f in schema.fields}
    present = {a.activity_id: {k for k in SCHEMA_ORDER if theme.field_id(a.activity_id, k) in ids} for a in theme.activities}
    choice = SchemaChoice()
    for key in SCHEMA_ORDER:
        choice.all[key] = any(key in present[a.activity_id] for a in theme.activities if theme.applicable(a, key))
    for a in theme.activities:
        own = {k: k in present[a.activity_id] for k in SCHEMA_ORDER if theme.applicable(a, k) and (k in present[a.activity_id]) != choice.all[k]}
        if own:
            choice.activities[a.activity_id] = own
    return choice


def reconcile(theme: Theme, choice: SchemaChoice, schema: DataPointSchema) -> SchemaChoice:
    """The newest schema is right about what is on: what was added or removed in the Workbench becomes the activity's own setting."""
    ids = {f.field_id for f in schema.fields}
    for a in theme.activities:
        for key in SCHEMA_ORDER:
            if not theme.applicable(a, key):
                continue
            present = theme.field_id(a.activity_id, key) in ids
            if present == effective(choice, a.activity_id, key):
                continue
            own = choice.activities.setdefault(a.activity_id, {})
            if present == choice.all.get(key, False):
                own.pop(key, None)
            else:
                own[key] = present
            if not own:
                del choice.activities[a.activity_id]
    for fid in list(choice.parked):
        if fid in ids:
            del choice.parked[fid]  # it is in the schema again: the live field wins
    return choice


class Draft:
    """The newest stored schema of a theme with its choice, as the page reads it."""

    def __init__(self, theme: Theme, registry: SchemaRegistry, store: ChoiceStore, doc: ChoiceDoc | None = None) -> None:
        self.theme, self.registry, self.store = theme, registry, store
        try:
            self.schema = registry.get(theme.schema_id)
        except KeyError:
            raise NotFound("This theme has no schema.") from None
        try:
            self.released: DataPointSchema | None = registry.latest_released(theme.schema_id)
        except KeyError:
            self.released = None
        self.doc = doc if doc is not None else store.get(theme.taxonomy.taxonomy_id, theme.taxonomy.version) or ChoiceDoc()
        stored = self.doc.choice_for(self.schema.version)
        choice = stored or infer_choice(theme, self.schema)
        self.choice = reconcile(theme, choice, self.schema) if choice.source == "graph" else choice  # a copied schema holds none of the generated values

    @property
    def shown(self) -> DataPointSchema:
        """The newest version; the released one if a newer version has the same content."""
        if self.released and self.schema.version > self.released.version and same_content(self.schema, self.released):
            return self.released
        return self.schema

    @property
    def draft_version(self) -> int | None:
        if self.released is None:
            return self.schema.version
        return self.schema.version if self.schema.version > self.released.version and not same_content(self.schema, self.released) else None


# --- building the schema from a choice -----------------------------------------------------------------------------------------


def _strip(field: FieldDefinition, ids: set[str], names: dict[str, str]) -> FieldDefinition:
    """A field that comes back from `parked`: rules and checks that name a value that is off now are left out."""
    for ref in (*(field.derived_rule.all_of + field.derived_rule.any_of if field.derived_rule else []),
                *(field.computed_from.inputs if field.computed_from else [])):
        if ref not in ids:
            raise Conflict(f"“{field.name}” is worked out from “{names.get(ref, ref)}”. Switch that on first.")
    c = field.check_config
    keep = lambda refs: [i for i in refs if i in ids]  # noqa: E731
    check = c.model_copy(update={
        "sum_of": keep(c.sum_of), "le_of": keep(c.le_of), "ratio_of": c.ratio_of if all(i in ids for i in c.ratio_of) else [],
        "part_of": c.part_of if c.part_of in ids else None, "sum_target_field": c.sum_target_field if c.sum_target_field in ids else None})
    rules = [r for r in field.rules if all(i in ids or i == field.field_id for i in rule_inputs(r))]
    return field.with_rules_replaced(check_config=check, rules=rules,
                                     planned_field_id=field.planned_field_id if field.planned_field_id in ids else None)


def _with_words_of(theme: Theme, activity: ActivityDefinition, key: str, field: FieldDefinition) -> FieldDefinition:
    """A generated value that is taken over keeps what a person added, but its words of the activity are those the activity has now.
    The `part_words` of a value are the words of the activity as they were generated, so they tell which of its search words came from it."""
    now = theme.generate(activity, key)
    if not field.part_words or set(field.part_words) == set(now.part_words):
        return field
    added = [w for w in field.seed_keywords if w not in field.part_words and w not in now.seed_keywords]
    return field.model_copy(update={"part_words": now.part_words, "seed_keywords": list(dict.fromkeys([*now.seed_keywords, *added]))})


def assemble(
    theme: Theme, choice: SchemaChoice, current: list[FieldDefinition],
) -> tuple[list[FieldDefinition], dict[str, dict]]:
    """The fields of the schema for a choice, and what is parked afterwards. `current` are the fields as stored; a field that is
    on and stored keeps its content, one that comes back from `parked` is what it was, a new one is generated."""
    stored = {f.field_id: f for f in current}
    parked = {k: FieldDefinition.model_validate(v) for k, v in choice.parked.items()}
    out: list[FieldDefinition] = []
    restored: list[FieldDefinition] = []
    seen: set[str] = set()
    for a in theme.activities:
        for key in SCHEMA_ORDER:
            if not theme.applicable(a, key):
                continue
            fid = theme.field_id(a.activity_id, key)
            seen.add(fid)
            if effective(choice, a.activity_id, key):
                if fid in stored:
                    out.append(_with_words_of(theme, a, key, stored[fid]))
                elif fid in parked:
                    out.append(_with_words_of(theme, a, key, parked.pop(fid)))
                    restored.append(out[-1])
                else:
                    out.append(theme.generate(a, key))
            elif fid in stored:
                parked[fid] = stored[fid]
        out += [f for f in current if f.field_id not in seen and (o := theme.owner(f.field_id)) and o[0] is a and not theme.is_generated(f.field_id)
                and not any(g.field_id == f.field_id for g in out)]
    placed = {f.field_id for f in out}
    out += [f for f in current if f.field_id not in placed and theme.owner(f.field_id) is None]
    ids = {f.field_id for f in out}
    names = {**{k: v.name for k, v in parked.items()}, **{f.field_id: f.name for f in current}}
    out = [_strip(f, ids, names) if f in restored else f for f in out]
    return out, {k: v.model_dump(mode="json") for k, v in parked.items()}


def _refusal_for_missing(before: list[FieldDefinition], after: list[FieldDefinition]) -> None:
    """409 when a field that is switched off is named by a rule, check or formula of a field that stays."""
    kept = {f.field_id for f in after}
    gone = {f.field_id: f for f in before if f.field_id not in kept}
    if not gone:
        return
    for f in after:
        refs = [*DataPointSchema.references(f), *([f.planned_field_id] if f.planned_field_id else [])]
        for ref in refs:
            if ref in gone and ref != f.field_id:
                raise Conflict(f"“{gone[ref].name}” is used in a rule of “{f.name}”. Change that rule first.")


# --- a schema the values are taken from --------------------------------------------------------------------------------------------


def _copy_of(taxonomy_id: str, source: DataPointSchema) -> list[FieldDefinition]:
    ids = {f.field_id for f in source.fields}

    def new(field_id: str) -> str:
        return f"{taxonomy_id}_copy_{field_id}" if field_id in ids else field_id

    out = []
    for f in source.fields:
        c = f.check_config
        check = c.model_copy(update={
            "part_of": new(c.part_of) if c.part_of else None, "sum_of": [new(i) for i in c.sum_of], "le_of": [new(i) for i in c.le_of],
            "ratio_of": [new(i) for i in c.ratio_of], "sum_target_field": new(c.sum_target_field) if c.sum_target_field else None})
        d = f.derived_rule
        derived = d.model_copy(update={"all_of": [new(i) for i in d.all_of], "any_of": [new(i) for i in d.any_of]}) if d else None
        computed = f.computed_from.model_copy(update={"inputs": [new(i) for i in f.computed_from.inputs]}) if f.computed_from else None
        out.append(f.model_copy(deep=True, update={
            "field_id": new(f.field_id), "version": 1, "status": FieldStatus.DRAFT, "effective_from": None, "check_config": check,
            "derived_rule": derived, "rules": [with_new_ids(r, new) for r in f.rules], "computed_from": computed,
            "during_extraction": [f"le_of:{new(k.removeprefix('le_of:'))}" if k.startswith("le_of:") else k for k in f.during_extraction],
            "planned_field_id": new(f.planned_field_id) if f.planned_field_id else None}))
    return out


# --- changes ------------------------------------------------------------------------------------------------------------------------


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SchemaDraftChange(_Body):
    base: DataPointSchema
    choice_version: int
    preset: Preset | None = None
    all: dict[str, bool] | None = None
    activity: str | None = None
    values: dict[str, bool] | None = None
    reset: bool | None = None
    source: Literal["graph", "schema"] | None = None
    schema_id: str | None = None
    version: int | None = None


def _one_change(body: SchemaDraftChange) -> str:
    chosen = [name for name, given in (("preset", body.preset), ("all", body.all), ("activity", body.activity), ("source", body.source)) if given is not None]
    if len(chosen) != 1 or (chosen[0] == "activity" and (body.values is None) == (not body.reset)):
        raise Invalid("Send one change at a time.")
    return chosen[0]


@cache
def _data_type(key: str) -> str:
    sample = ActivityDefinition(activity_id="a", name="a", in_scope_description="a", out_of_scope_description="", seed_keywords=["a"])
    return generated_field(sample, "t", 1, key, ActivityFacts(parts=("p",), materials=("m",))).data_type.value


def _activity(theme: Theme, activity_id: str) -> ActivityDefinition:
    found = next((a for a in theme.activities if a.activity_id == activity_id), None)
    if found is None:
        raise Invalid(f"Unknown activity: {activity_id}.")
    return found


def _set_for_all(theme: Theme, choice: SchemaChoice, values: dict[str, bool]) -> None:
    for key in values:
        if key not in VALUE_OF:
            raise Invalid(f"Unknown value: {key}.")
    choice.all.update(values)


def _set_for_activity(theme: Theme, choice: SchemaChoice, current: list[FieldDefinition], activity: ActivityDefinition, values: dict[str, bool]) -> list[FieldDefinition]:
    """Own values are switched by their field id: parked or back. Returns `current` with that done."""
    parked = choice.parked
    stored = {f.field_id: f for f in current}
    own = choice.activities.setdefault(activity.activity_id, {})
    for key, on in values.items():
        if key in VALUE_OF:
            if not theme.applicable(activity, key):
                raise Invalid(f"{activity.name} has no value “{VALUE_OF[key].name}”.")
            if on == choice.all.get(key, False):
                own.pop(key, None)
            else:
                own[key] = on
            continue
        owned = theme.owner(key)
        if owned is None or owned[0] is not activity or theme.is_generated(key) or (key not in stored and key not in parked):
            raise Invalid(f"Unknown value: {key}.")
        if on and key in parked:
            current = [*current, FieldDefinition.model_validate(parked.pop(key))]
        elif not on and key in stored:
            parked[key] = stored[key].model_dump(mode="json")
            current = [f for f in current if f.field_id != key]
    if not own:
        del choice.activities[activity.activity_id]
    return current


def _switch_to_schema(
    theme: Theme, choice: SchemaChoice, current: list[FieldDefinition], registry: SchemaRegistry, body: SchemaDraftChange,
) -> tuple[list[FieldDefinition], DataPointSchema]:
    try:
        source = registry.get(body.schema_id or "", body.version)
    except KeyError:
        raise NotFound("Schema not found") from None
    if source.schema_id == theme.schema_id:
        raise Invalid("Choose another schema.")
    if not source.release_flag:
        raise Invalid("This version is not released.")
    if choice.source == "graph":
        choice.held = [f.field_id for f in current if not theme.is_generated(f.field_id)]
        choice.parked.update({f.field_id: f.model_dump(mode="json") for f in current})
    choice.source = "schema"
    choice.copied_from = CopiedFrom(schema_id=source.schema_id, version=source.version, name=source.name)
    return _copy_of(theme.taxonomy.taxonomy_id, source), source


def _switch_to_graph(choice: SchemaChoice) -> list[FieldDefinition]:
    held = [FieldDefinition.model_validate(choice.parked.pop(i)) for i in choice.held if i in choice.parked]
    choice.source, choice.copied_from, choice.held = "graph", None, []
    return held


def _apply(draft: Draft, body: SchemaDraftChange, what: str) -> tuple[SchemaChoice, list[FieldDefinition], DataPointSchema]:
    """The new choice, the new fields and the schema they go into."""
    theme, choice, current = draft.theme, draft.choice.model_copy(deep=True), list(draft.schema.fields)
    schema = draft.schema
    if what == "source":
        if body.source == "schema":
            fields, source = _switch_to_schema(theme, choice, current, draft.registry, body)
            return choice, fields, schema.model_copy(update={"default_applicability": source.default_applicability, "object_types": source.object_types})
        if choice.source == "schema":
            current = _switch_to_graph(choice)
            return choice, current, schema.model_copy(update={"default_applicability": None, "object_types": []})
        return choice, current, schema
    if choice.source == "schema":
        raise Conflict(FROM_A_SCHEMA)
    if what == "preset":
        choice.all = {k: k in preset_keys(body.preset) for k in SCHEMA_ORDER}
    elif what == "all":
        _set_for_all(theme, choice, body.all)
    else:
        activity = _activity(theme, body.activity)
        if body.reset:
            choice.activities.pop(activity.activity_id, None)
        else:
            current = _set_for_activity(theme, choice, current, activity, body.values)
    return choice, current, schema


def _check_base(draft: Draft, body: SchemaDraftChange) -> None:
    if body.choice_version != draft.doc.choice_version or not same_content(body.base, draft.schema):
        raise Conflict(f"{draft.schema.name} {CHANGED}")


def change(theme: Theme, registry: SchemaRegistry, body: SchemaDraftChange) -> Draft:
    """One change to the draft, saved at once. The choice document is locked first, then the schema is saved, then the choice."""
    what = _one_change(body)
    store = ChoiceStore(registry.dsn)
    done: list[Draft] = []

    def edit(doc: ChoiceDoc) -> ChoiceDoc:
        draft = Draft(theme, registry, store, doc)
        _check_base(draft, body)
        choice, current, schema = _apply(draft, body, what)
        if choice.source == "graph":
            fields, parked = assemble(theme, choice, current)
            choice.parked = parked
        else:
            fields = current
        if not fields:
            raise Invalid("A schema needs at least one value.")
        if choice.source == "graph":
            fields = theme.settle(list(draft.schema.fields), fields)
        _refusal_for_missing(list(draft.schema.fields), fields)
        wanted = schema.model_copy(update={"fields": fields, "version": draft.schema.version})
        try:
            saved = registry.save_draft(draft.schema, wanted)
        except SchemaVersionConflict as exc:
            raise Conflict(str(exc)) from exc
        doc = doc.model_copy(update={"choice_version": doc.choice_version + 1, "versions": {**doc.versions, str(saved.version): choice}})
        done.append(Draft(theme, registry, store, doc))
        return doc

    store.change(theme.taxonomy.taxonomy_id, theme.taxonomy.version, edit)
    return done[0]


def discard(theme: Theme, registry: SchemaRegistry, choice_version: int) -> Draft:
    """Back to the newest released version with its own choice; a draft nobody used is deleted, a used one stays in the history."""
    store = ChoiceStore(registry.dsn)
    done: list[Draft] = []

    def edit(doc: ChoiceDoc) -> ChoiceDoc:
        draft = Draft(theme, registry, store, doc)
        if choice_version != doc.choice_version:
            raise Conflict(f"{draft.schema.name} {CHANGED}")
        released = draft.released
        if released is None:
            raise Conflict("There is no approved version to go back to.")
        versions = dict(doc.versions)
        newest = draft.schema
        while newest.version > released.version and registry.delete_draft(theme.schema_id, newest.version):
            versions.pop(str(newest.version), None)
            newest = registry.get(theme.schema_id)
        if newest.version > released.version and not same_content(newest, released):
            newest = registry.save(released)
        own = doc.choice_for(released.version)
        if own is not None:
            versions[str(newest.version)] = own
        doc = doc.model_copy(update={"choice_version": doc.choice_version + 1, "versions": versions})
        done.append(Draft(theme, registry, store, doc))
        return doc

    store.change(theme.taxonomy.taxonomy_id, theme.taxonomy.version, edit)
    return done[0]


# --- the first draft and the next versions ---------------------------------------------------------------------------------------


def add_standard_rules(theme: Theme, registry: SchemaRegistry) -> tuple[Draft, int]:
    """Fills the template where a schema from before lacks it and adds the standard rules it lacks, in one draft.
    Stores nothing when there is nothing to add. Answers the draft and the number of rules added."""
    store = ChoiceStore(registry.dsn)
    done: list[tuple[Draft, int]] = []

    def edit(doc: ChoiceDoc) -> ChoiceDoc:
        draft = Draft(theme, registry, store, doc)
        if draft.choice.source == "schema":
            raise Conflict(OTHER_RULES)
        fields = list(draft.schema.fields)
        added = standard_rules.missing(theme.taxonomy.taxonomy_id, theme.activity_ids, fields)
        filled = theme.settle(fields, standard_rules.fill_template(fields, theme.generated_now), add=True)
        if filled == fields:
            done.append((draft, 0))
            return doc
        try:
            saved = registry.save_draft(draft.schema, draft.schema.model_copy(update={"fields": filled}))
        except SchemaVersionConflict as exc:
            raise Conflict(str(exc)) from exc
        doc = doc.model_copy(update={"choice_version": doc.choice_version + 1, "versions": {**doc.versions, str(saved.version): draft.choice}})
        done.append((Draft(theme, registry, store, doc), added))
        return doc

    store.change(theme.taxonomy.taxonomy_id, theme.taxonomy.version, edit)
    return done[0]


def previous_released(taxonomies, registry: SchemaRegistry, taxonomy: Taxonomy) -> tuple[Theme, DataPointSchema] | None:
    """The newest approved version before this one that has a released schema, with that schema."""
    for before in sorted(taxonomies.list_versions(taxonomy.taxonomy_id), key=lambda t: -t.version):
        if before.version >= taxonomy.version or before.status != TaxonomyStatus.RATIFIED:
            continue
        try:
            return Theme(before), registry.latest_released(schema_id_for(before.taxonomy_id, before.version))
        except KeyError:
            continue
    return None


def start_draft(taxonomies, registry: SchemaRegistry, taxonomy: Taxonomy) -> DataPointSchema:
    """After the approval of a theme: its schema as a draft with "Recommended", or with the choice of the version before.
    Nothing is released; a person with the role approver does that on the Theme Machine."""
    theme = Theme(taxonomy)
    store = ChoiceStore(registry.dsn)
    choice: SchemaChoice | None = None
    current: list[FieldDefinition] = []
    carried: DataPointSchema | None = None
    if before := previous_released(taxonomies, registry, taxonomy):
        old_theme, carried = before
        doc = store.get(old_theme.taxonomy.taxonomy_id, old_theme.taxonomy.version)
        if doc and (known := doc.choice_for(carried.version)):
            choice = reconcile(old_theme, known, carried)
            # what belongs to an activity this version no longer has does not come along
            current = [f for f in carried.fields if theme.owner(f.field_id) is not None or old_theme.owner(f.field_id) is None]
    if choice is None:
        choice = SchemaChoice(all={k: k in preset_keys("recommended") for k in SCHEMA_ORDER})
    if choice.source == "schema":
        fields = current
    else:
        fields, choice.parked = assemble(theme, choice, current)
        have = {f.field_id for f in fields}  # the theme's own KPIs are "Other values", as build_taxonomy_schema adds them
        fields += [k.model_copy(update={"version": taxonomy.version}) for k in taxonomy.theme.kpis if k.field_id not in have]
        fields = theme.settle(current, fields, add=carried is None)
    if not fields:
        raise Invalid("A schema needs at least one value.")
    built = DataPointSchema(
        schema_id=theme.schema_id, name=f"{taxonomy.name} v{taxonomy.version}",
        description=f"Generated from taxonomy {taxonomy.taxonomy_id} v{taxonomy.version}.", fields=fields)
    if choice.source == "schema" and carried is not None:
        built = built.model_copy(update={"default_applicability": carried.default_applicability, "object_types": carried.object_types})
    saved = registry.save(bump_changed_fields(built, carried))  # a value whose words changed is its next field version
    store.change(taxonomy.taxonomy_id, taxonomy.version, lambda doc: doc.model_copy(update={
        "choice_version": doc.choice_version + 1, "versions": {**doc.versions, str(saved.version): choice}}))
    return saved


def rebuild(theme: Theme, registry: SchemaRegistry) -> DataPointSchema | None:
    """"New version from the theme" in the Workbench: the generated values again, from the stored choice, with the own values
    and the "other values" kept. None when the theme has no stored choice (the Workbench then builds as before)."""
    store = ChoiceStore(registry.dsn)
    saved: list[DataPointSchema] = []

    def edit(doc: ChoiceDoc) -> ChoiceDoc:
        draft = Draft(theme, registry, store, doc)
        if draft.choice.source == "schema":
            raise Conflict("The values come from a schema. Switch back to Theme Graph in Theme Lab first.")
        choice = draft.choice.model_copy(deep=True)
        choice.parked = {k: v for k, v in choice.parked.items() if not theme.is_generated(k)}
        kept = [f for f in draft.schema.fields if not theme.is_generated(f.field_id)]
        fields, parked = assemble(theme, choice, kept)
        fields = theme.settle(list(draft.schema.fields), fields, add=True)
        choice.parked = parked
        built = draft.schema.model_copy(update={"fields": fields})
        saved.append(registry.save(bump_changed_fields(built, draft.schema)))
        return doc.model_copy(update={"choice_version": doc.choice_version + 1, "versions": {**doc.versions, str(saved[0].version): choice}})

    if store.get(theme.taxonomy.taxonomy_id, theme.taxonomy.version) is None:
        return None
    store.change(theme.taxonomy.taxonomy_id, theme.taxonomy.version, edit)
    return saved[0]


def has_choice(registry: SchemaRegistry, taxonomy: Taxonomy) -> bool:
    doc = ChoiceStore(registry.dsn).get(taxonomy.taxonomy_id, taxonomy.version)
    return bool(doc and doc.versions)


# --- what the page reads -------------------------------------------------------------------------------------------------------------


class SchemaSummary(BaseModel):
    """Where the schema of a theme stands, on `ThemeState`."""

    approved_version: int | None = None
    approved_by: str | None = None
    approved_at: str | None = None
    draft_version: int | None = None


def summary(registry: SchemaRegistry, taxonomy: Taxonomy) -> SchemaSummary:
    schema_id = schema_id_for(taxonomy.taxonomy_id, taxonomy.version)
    try:
        newest = registry.get(schema_id)
    except KeyError:
        return SchemaSummary()
    try:
        released = registry.latest_released(schema_id)
    except KeyError:
        return SchemaSummary(draft_version=newest.version)
    newer = newest.version > released.version and not same_content(newest, released)
    return SchemaSummary(approved_version=released.version, approved_by=released.released_by, approved_at=released.released_at,
                         draft_version=newest.version if newer else None)


class DraftValue(BaseModel):
    field_id: str
    key: str
    name: str
    type: str
    meaning: str
    on: bool
    changed_here: bool
    only_here: bool
    rules: int


class DraftForAll(BaseModel):
    key: str
    name: str
    on: bool
    differs: int


class DraftActivity(BaseModel):
    activity_id: str
    name: str
    values: list[DraftValue]


class DraftGroup(BaseModel):
    id: str
    name: str
    question: str
    for_all: list[DraftForAll]
    activities: list[DraftActivity]
    values: list[dict] = Field(default_factory=list, description="Group `copied` only: the values of the schema they are taken from.")


class DraftOwn(BaseModel):
    field_id: str
    name: str
    type: str
    on: bool
    rules: int


class DraftApproved(BaseModel):
    version: int
    released_by: str | None
    released_at: str | None


class SchemaDraftView(BaseModel):
    schema_: DataPointSchema = Field(alias="schema")
    choice_version: int
    approved: DraftApproved | None
    source: Literal["graph", "schema"]
    copied_from: CopiedFrom | None
    preset: Preset | None
    groups: list[DraftGroup]
    own: dict[str, list[DraftOwn]]
    other: list[DraftOwn]
    template_missing: list[str]
    standard_missing: int

    model_config = ConfigDict(populate_by_name=True)


def _rule_counts(schema: DataPointSchema) -> dict[str, int]:
    counts: dict[str, int] = {}
    for f in schema.fields:
        for ref in DataPointSchema.references(f):
            if ref != f.field_id:
                counts[ref] = counts.get(ref, 0) + 1
    return counts


def _preset_of(choice: SchemaChoice) -> Preset | None:
    on = {k for k, v in choice.all.items() if v}
    return next((p for p in ("recommended", "today", "all", "none") if preset_keys(p) == on), None)


def _copied_group(draft: Draft) -> DraftGroup:
    name = draft.choice.copied_from.name if draft.choice.copied_from else "a schema"
    rows = [{"field_id": f.field_id, "name": f.name, "type": f.data_type.value, "on": True} for f in draft.schema.fields]
    return DraftGroup(id="copied", name=f"Values of {name}", question="", for_all=[], activities=[], values=rows)


def _group_views(draft: Draft, counts: dict[str, int]) -> list[DraftGroup]:
    theme, choice = draft.theme, draft.choice
    ids = {f.field_id for f in draft.schema.fields}
    views = []
    for gid, gname, question in GROUPS:
        keys = [v.key for v in VALUES if v.group == gid]
        for_all = [DraftForAll(
            key=k, name=VALUE_OF[k].name, on=choice.all.get(k, False),
            differs=sum(effective(choice, a.activity_id, k) != choice.all.get(k, False) for a in theme.activities if theme.applicable(a, k)))
            for k in keys]
        rows = [DraftActivity(activity_id=a.activity_id, name=a.name, values=[
            DraftValue(field_id=theme.field_id(a.activity_id, k), key=k, name=VALUE_OF[k].name, type=_data_type(k), meaning=VALUE_OF[k].meaning,
                     on=theme.field_id(a.activity_id, k) in ids, changed_here=k in choice.activities.get(a.activity_id, {}),
                     only_here=k in ONLY_WITH_GRAPH, rules=counts.get(theme.field_id(a.activity_id, k), 0))
            for k in keys if theme.applicable(a, k)]) for a in theme.activities]
        views.append(DraftGroup(id=gid, name=gname, question=question, for_all=for_all, activities=rows))
    return views


def _own_values(draft: Draft, counts: dict[str, int]) -> tuple[dict[str, list[DraftOwn]], list[DraftOwn]]:
    theme = draft.theme
    own: dict[str, list[DraftOwn]] = {}
    other: list[DraftOwn] = []
    entries = [(f, True) for f in draft.schema.fields] + [(FieldDefinition.model_validate(v), False) for v in draft.choice.parked.values()]
    for f, on in entries:
        if theme.is_generated(f.field_id):
            continue
        row = DraftOwn(field_id=f.field_id, name=f.name, type=f.data_type.value, on=on, rules=counts.get(f.field_id, 0))
        owned = theme.owner(f.field_id)
        if owned is None:
            other.append(row)
        else:
            own.setdefault(owned[0].activity_id, []).append(row)
    return own, other


def view(draft: Draft) -> SchemaDraftView:
    """What `GET …/schema-draft` answers."""
    counts = _rule_counts(draft.schema)
    own, other = _own_values(draft, counts)
    released = draft.released
    from_schema = draft.choice.source == "schema"
    return SchemaDraftView(
        schema=draft.shown, choice_version=draft.doc.choice_version,
        approved=DraftApproved(version=released.version, released_by=released.released_by, released_at=released.released_at) if released else None,
        source=draft.choice.source, copied_from=draft.choice.copied_from, preset=None if from_schema else _preset_of(draft.choice),
        groups=[_copied_group(draft)] if from_schema else _group_views(draft, counts), own={} if from_schema else own,
        other=[] if from_schema else other, template_missing=[f.name for f in draft.shown.fields if open_entries(f)],
        standard_missing=0 if from_schema else standard_rules.missing(draft.theme.taxonomy.taxonomy_id, draft.theme.activity_ids, list(draft.shown.fields)))
