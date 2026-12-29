"""Names to ids for a routed read (spec agent-reads-by-name): the model writes `RWE`, `Scope 1 emissions` or `DAX`,
the capability needs the company UUID, the metric `field_id` or the portfolio id. Deterministic, no model call."""
from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from typing import Any

from sqlalchemy import select

from arp.config import Settings
from arp.core.auth import Principal
from arp.core.company_names import NameFit, alias_isin, fit, has_legal_form, other_legal_form, words
from arp.db.postgres_models import PortfolioModel
from arp.db.session import transaction
from arp.db.strata_dataset import shown_ids, stored_args
from arp.platform.agent.catalog import catalog
from arp.platform.semantic import registry
from arp.platform.semantic.metrics import MetricDef, merge_catalog, metrics_named, search_catalog
from arp.platform.semantic.query_engine import (
    ResolveEntitiesRequest,
    SearchMetricsRequest,
    UnresolvedEntityReference,
    check_company_ids,
    resolve_entities,
    search_metrics,
)
from arp.storage.taxonomy_store import TaxonomyStore

log = logging.getLogger(__name__)
PROMPT_NAMES_LIMIT = 50
SIMILAR_LIMIT = 5
UNKNOWN_METRIC = "unknown field or metric: "
_LOOKUP_LIMIT = 50  # the most `resolve_entities` returns; a whole-word match must not be cut off by the default 10
_WORDS = re.compile(r"[A-Za-z0-9]+")
_PORTFOLIO_ID_ARGS = ("portfolio_ids", "portfolio_id")


_OTHER_NAMES = ("security name", "stewardship name")  # the company goes by a name that is not the registry's


class ReadArgError(ValueError):
    """A name in a read's arguments that matches nothing, or too much; the message is the turn's `error`."""

    def __init__(self, message: str, *, typed: str = "", choices: Sequence[str] = ()) -> None:
        super().__init__(message)
        self.choice = {"typed": typed, "names": list(choices)} if choices else None  # what the person can pick from


def _ask_which(label: str, typed: str, names: list[str]) -> ReadArgError:
    return ReadArgError(f'Which {label} do you mean by "{typed}"? {", ".join(names)}', typed=typed, choices=names)


def _whole_words(value: str, name: str) -> bool:
    """`value`'s words appear one after another in `name` (`E.ON` is in `E.ON SE`, not in `AEON`)."""
    wanted = [w.lower() for w in _WORDS.findall(value)]
    have = [w.lower() for w in _WORDS.findall(name)]
    return bool(wanted) and any(have[i:i + len(wanted)] == wanted for i in range(len(have) - len(wanted) + 1))


def _registered_metrics() -> list[MetricDef]:
    source = registry.get("MetricSource")
    return search_catalog(merge_catalog(source.list_metrics(), source.overlays()))


def _metric_field_ids(values: list[str], metrics: list[MetricDef]) -> list[str]:
    """The ids of every metric the values name, in the given order; a value nothing matches stays as given."""
    return list(dict.fromkeys(i for v in values for i in ([m.field_id for m in metrics_named(v, metrics)] or [v])))


def _id_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _metric_id(value: str, metrics: list[MetricDef]) -> str:
    if any(m.field_id == value for m in metrics):
        return value
    spelled = [m for m in metrics if _id_key(m.field_id) == _id_key(value)]  # `pg capacity` for `pg_capacity`: an id is not a name
    if len(spelled) == 1:
        return spelled[0].field_id
    found = metrics_named(value, metrics)
    if len(found) == 1:
        return found[0].field_id
    builtin = [m for m in found if m.source_kind == "builtin"]
    if len(found) > 1 and len(builtin) == 1:
        return builtin[0].field_id
    # A whole-company question does not read the values of objects, nor the green bond report (`gb_…`): that is about financed projects.
    plain = [m for m in found if not m.object_type and not m.field_id.startswith("gb_")]
    if len(found) > 1 and len(plain) == 1:
        return plain[0].field_id
    if found:
        raise ReadArgError(f'Several metrics are called "{value}": {", ".join(shown_ids(m.field_id) for m in found)}')
    return value


def similar_metrics_suffix(error: str) -> str:
    """` Metrics with a similar name: <id> (<name>), …` for an `unknown field or metric: <value>` error, else ''."""
    if not error.startswith(UNKNOWN_METRIC):
        return ""
    value = error[len(UNKNOWN_METRIC):]
    found = search_metrics(SearchMetricsRequest(query=value.replace("_", " "), limit=SIMILAR_LIMIT)).metrics
    return ". Metrics with a similar name: " + ", ".join(f"{shown_ids(m.field_id)} ({m.name})" for m in found) if found else ""


def _entity_id(value: str, kind: str, label: str) -> str:
    """The id of the one `kind` entity `value` names: an exact match, or the only candidate that holds the value as
    whole words."""
    if not value.strip():
        raise ReadArgError(f'No {label} matches "{value}".')
    found = resolve_entities(ResolveEntitiesRequest(query=value, kind=kind, limit=_LOOKUP_LIMIT))
    candidates = found.candidates
    if found.status == "exact":
        return candidates[0].id
    if any(c.id == value for c in candidates):
        return value
    if found.status == "not_found":
        raise ReadArgError(f'No {label} matches "{value}".')
    whole = [c for c in candidates if _whole_words(value, c.name)]
    if len(whole) == 1:
        return whole[0].id
    raise _ask_which(label, value, [c.name for c in candidates[:SIMILAR_LIMIT]])


def company_id(value: str) -> str:
    """The company a name means: an exact name or identifier, the only one whose name is the typed one without its legal
    form, or the only one whose name starts with it. Anything else asks, with the best fitting names first."""
    try:
        check_company_ids([value])
        return value
    except UnresolvedEntityReference:
        pass
    if not value.strip():
        raise ReadArgError(f'No company matches "{value}".')
    alias = alias_isin(value)
    found = resolve_entities(ResolveEntitiesRequest(query=f"ISIN:{alias}" if alias else value, kind="company", limit=_LOOKUP_LIMIT))
    one_word = found.status == "not_found" and _WORDS.search(value) is not None
    if one_word:  # accents and umlauts written out differently
        found = resolve_entities(ResolveEntitiesRequest(query=_longest_word(value), kind="company", limit=_LOOKUP_LIMIT))
    typed_id = [c for c in found.candidates if c.match_reason.startswith("identifier")]
    if found.status == "exact" and (alias or not typed_id) and not one_word:
        return found.candidates[0].id
    fits = {c.id: fit(value, c.name) for c in found.candidates}
    settled = _settled(value, {c.id: c.name for c in found.candidates}, fits)
    if settled:
        return settled
    if found.status == "exact" and not one_word:  # one word of "Eli Lilly & Pfizer" is not the company
        return found.candidates[0].id
    near = sorted((c for c in found.candidates if fits[c.id] < NameFit.LETTERS or (c.match_reason in _OTHER_NAMES and not one_word)), key=lambda c: fits[c.id])
    if not near:
        raise ReadArgError(f'No company matches "{value}".')
    raise _ask_which("company", value, [c.name for c in near[:SIMILAR_LIMIT]])


def _settled(value: str, names: dict[str, str], fits: dict[str, NameFit]) -> str | None:
    """The one company `value` can mean, None when the person has to choose."""
    levels = {level: [i for i, f in fits.items() if f == level] for level in NameFit}
    best = levels[NameFit.LEGAL_NAME]
    if levels[NameFit.REGISTERED_SHARE]:
        best = best + levels[NameFit.REGISTERED_SHARE] + levels[NameFit.LEADING_WORDS]
    elif not best and not levels[NameFit.INNER_WORDS]:  # "Porsche": PORSCHE AUTOMOBIL HOLDING or DR ING HC F PORSCHE
        best = levels[NameFit.LEADING_WORDS]
    if len(best) > 1 and has_legal_form(value):  # a typed legal form decides: "Siemens AG" is not SIEMENS LTD
        best = [i for i in best if fits[i] < NameFit.LEADING_WORDS and set(words(value)) <= set(words(names[i]))]
    return best[0] if len(best) == 1 and not other_legal_form(value, names[best[0]]) else None


def _longest_word(value: str) -> str:
    return max(words(value), key=len)


def _portfolio_id(value: str) -> str:
    return _entity_id(value, "portfolio", "portfolio")


def _each(args: dict[str, Any], key: str, resolve) -> None:
    value = args.get(key)
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        args[key] = [resolve(v) for v in value]
    elif isinstance(value, str):
        args[key] = resolve(value)


def resolve_read_args(capability_id: str, args: dict[str, Any], _principal: Principal) -> dict[str, Any]:
    """`args` with company, portfolio, theme and metric names replaced by ids, for the arguments the capability has;
    raises `ReadArgError` when a name matches nothing or several. A value that is already an id is kept."""
    cap = next((c for c in catalog() if c.id == capability_id), None)
    fields = cap.input_model.model_fields if cap else {}
    out = stored_args(args)
    if "company_ids" in fields:
        _each(out, "company_ids", company_id)
    for key in _PORTFOLIO_ID_ARGS:
        if key in fields:
            _each(out, key, _portfolio_id)
    if "taxonomy_id" in fields:
        _each(out, "taxonomy_id", lambda v: _entity_id(v, "taxonomy", "theme"))
    if capability_id == "aggregate_holdings" and isinstance(out.get("filters"), dict):
        out["filters"] = dict(out["filters"])
        _each(out["filters"], "company_id", company_id)
        _each(out["filters"], "portfolio_id", _portfolio_id)
    if "field_ids" in fields and isinstance(out.get("field_ids"), list) and all(isinstance(v, str) for v in out["field_ids"]):
        out["field_ids"] = _metric_field_ids(out["field_ids"], _registered_metrics())
    if "metric_id" in fields and isinstance(out.get("metric_id"), str):
        out["metric_id"] = _metric_id(out["metric_id"], _registered_metrics())
    return out


def names_line(label: str, names: Sequence[tuple[str, str]]) -> str:
    """`<label>: <id> = <name>; …` for the router and gather prompts, '' when there is no name."""
    return f"{label}: " + "; ".join(f"{ident} = {name}" for ident, name in names) if names else ""


def stored_portfolios() -> list[tuple[str, str]]:
    """`(id, name)` of the stored portfolios, sorted by id, at most 50; empty when they cannot be read."""
    try:
        with transaction() as session:
            rows = sorted((pid, name) for pid, name in session.execute(select(PortfolioModel.portfolio_id, PortfolioModel.name)))
    except Exception:  # noqa: BLE001 - the prompt goes on without the line
        log.warning("Router prompt: the stored portfolios could not be read", exc_info=True)
        return []
    return rows[:PROMPT_NAMES_LIMIT]


def portfolios_line() -> str:
    """The `Portfolios: <id> = <name>; …` prompt line, '' when there is no stored portfolio or it cannot be read."""
    return names_line("Portfolios", stored_portfolios())


def stored_themes(settings: Settings) -> list[tuple[str, str]]:
    """`(id, name)` of the taxonomies with a ratified version (that version's name), sorted by id, at most 50."""
    try:
        store = TaxonomyStore(settings.postgres_dsn)
        found = []
        for taxonomy in sorted(store.list_all(), key=lambda t: t.taxonomy_id):
            ratified = store.latest_ratified(taxonomy.taxonomy_id)
            if ratified is not None:
                found.append((taxonomy.taxonomy_id, ratified.name))
    except Exception:  # noqa: BLE001
        log.warning("Router prompt: the ratified themes could not be read", exc_info=True)
        return []
    return found[:PROMPT_NAMES_LIMIT]
