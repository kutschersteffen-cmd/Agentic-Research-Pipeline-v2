"""Names to ids for a routed read (spec agent-reads-by-name, slice 1): metrics, companies, portfolios and themes,
the router prompt's `Portfolios:` and `Themes:` lines, and enum arguments in the capability lines."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from arp.agent import read_args
from arp.agent.read_args import ReadArgError, names_line, resolve_read_args, similar_metrics_suffix
from arp.agent.router import system_prompt, user_prompt
from arp.api.auth import Principal
from arp.config import Settings
from arp.db.companies import resolve
from arp.db.models import IdScheme
from arp.db.postgres_models import PortfolioModel
from arp.db.session import transaction
from arp.platform.semantic import registry
from arp.platform.semantic.metrics import MetricDef, MetricOverlay
from arp.schemas.taxonomy import DerivationMethod, ThemeDefinition
from arp.storage.taxonomy_store import TaxonomyStore

WHO = Principal(user_id="u", name="u", role="analyst")
RWE = "7c3df530-407b-468c-9459-b0957ddeb6c8"


class _Metrics:
    """A MetricSource: one extracted metric named like the built-in `scope1_emissions`, a synonym on the built-in
    and two extracted metrics that share a name."""

    def list_metrics(self):
        def extracted(field_id, name, object_type=None):
            return MetricDef(field_id=field_id, name=name, aggregation_policy="sum", source_kind="extracted", object_type=object_type)

        return [extracted("tp_h_scope1_emissions", "Scope 1 emissions"), extracted("a_capex", "Capex"), extracted("b_capex", "Capex"),
                extracted("na_waste_hazardous_t", "Hazardous waste"), extracted("ws_hazardous_t", "Hazardous waste", "waste"),
                extracted("sk_oilgas_methane_t", "Methane emissions"), extracted("mt_emissions_t", "Methane emissions", "methane"),
                extracted("x_methane_t", "Methane emissions"), extracted("a_flare", "Gas flared", "methane"), extracted("b_flare", "Gas flared", "methane"),
                extracted("pg_capacity", "Installed capacity", "power_generation"), extracted("gb_installed_capacity", "Installed capacity")]

    def overlays(self):
        return [MetricOverlay(field_id="scope1_emissions", synonyms=["GHG scope 1"])]


@pytest.fixture
def metrics(monkeypatch):
    real = registry.get
    monkeypatch.setattr(registry, "get", lambda port: _Metrics() if port == "MetricSource" else real(port))


def fields(*values):
    return resolve_read_args("query_facts", {"field_ids": list(values)}, WHO)["field_ids"]


def test_a_metric_field_id_brings_the_metrics_of_the_same_name(metrics):  # AC-25
    assert fields("tp_h_scope1_emissions") == ["tp_h_scope1_emissions", "scope1_emissions"]


def test_a_metric_name_or_synonym_brings_every_metric_of_that_name(metrics):  # AC-2, AC-44
    assert fields("Scope 1 emissions") == ["scope1_emissions", "tp_h_scope1_emissions"]
    assert fields("GHG scope 1") == ["scope1_emissions", "tp_h_scope1_emissions"]
    assert fields("scope1_emissions", "tp_h_scope1_emissions") == ["scope1_emissions", "tp_h_scope1_emissions"]
    assert fields("scope_1_ghg_emissions", "ghg_scope_1", "scope_1") == ["scope1_emissions", "tp_h_scope1_emissions"]


def test_a_metric_nothing_matches_stays_as_given(metrics):  # AC-4
    assert fields("zz_no_such_metric", "waci") == ["zz_no_such_metric", "waci"]


def test_a_single_metric_name_takes_the_builtin_and_refuses_a_tie(metrics):  # AC-26, AC-27
    assert resolve_read_args("aggregate_holdings", {"metric_id": "Scope 1 emissions"}, WHO)["metric_id"] == "scope1_emissions"
    assert resolve_read_args("aggregate_holdings", {"metric_id": "waci"}, WHO)["metric_id"] == "waci"
    assert resolve_read_args("aggregate_holdings", {"metric_id": "holding_value"}, WHO)["metric_id"] == "market_value_eur"
    with pytest.raises(ReadArgError) as tie:
        resolve_read_args("aggregate_holdings", {"metric_id": "capex"}, WHO)
    assert str(tie.value) == 'Several metrics are called "capex": a_capex, b_capex'


def test_a_name_shared_with_a_field_of_an_object_type_takes_the_one_that_is_not(metrics):
    assert resolve_read_args("aggregate_holdings", {"metric_id": "Hazardous waste"}, WHO)["metric_id"] == "na_waste_hazardous_t"
    for name in ("Methane emissions", "Gas flared"):  # two plain metrics, or none: still a tie
        with pytest.raises(ReadArgError, match=f'Several metrics are called "{name}"'):
            resolve_read_args("aggregate_holdings", {"metric_id": name}, WHO)


def test_the_capacity_of_financed_projects_is_not_the_capacity_of_a_company(metrics):
    with pytest.raises(ReadArgError, match='Several metrics are called "Installed capacity"'):
        resolve_read_args("aggregate_holdings", {"metric_id": "Installed capacity"}, WHO)


def test_a_field_id_written_with_spaces_finds_its_own_field_before_names_are_compared(metrics):
    for text, field_id in (("pg capacity", "pg_capacity"), ("ws hazardous t", "ws_hazardous_t"), ("gb installed capacity", "gb_installed_capacity")):
        assert resolve_read_args("aggregate_holdings", {"metric_id": text}, WHO)["metric_id"] == field_id


def test_an_unknown_metric_error_lists_similar_names(metrics):  # AC-5
    suffix = similar_metrics_suffix("unknown field or metric: emissions_scope")
    assert suffix.startswith(". Metrics with a similar name: scope1_emissions (Scope 1 emissions), ")
    assert len(suffix.split("), ")) <= 5
    assert similar_metrics_suffix("unknown field or metric: zz_no_such_metric") == ""
    assert similar_metrics_suffix("something else") == ""


def test_company_ids_that_are_ids_are_kept_without_a_lookup(metrics, monkeypatch):  # AC-24
    monkeypatch.setattr(read_args, "resolve_entities", lambda _req: pytest.fail("looked up"))
    ids = [RWE, "ISIN:DE0007037129"]
    assert resolve_read_args("query_facts", {"company_ids": ids, "field_ids": ["x"]}, WHO)["company_ids"] == ids


def _company(name, universe_id):
    with transaction() as s:
        return str(resolve(s, [(IdScheme.UNIVERSE, universe_id)], name=name, allow_create=True).company_id)


def companies(*values):
    return resolve_read_args("query_stewardship", {"company_ids": list(values)}, WHO)["company_ids"]


def test_a_company_name_resolves_to_its_uuid_or_says_why_not(pg):  # AC-6, AC-8, AC-22
    rwe = _company("RWE AG", "RWE")
    _company("SIEMENS ENERGY N AG", "ENR")
    _company("SIEMENS ENERGY INDIA LTD", "SIEMENS_IN")
    assert companies("RWE", rwe) == [rwe, rwe]
    with pytest.raises(ReadArgError, match='No company matches "Zzyzx Nonexistent".'):
        companies("Zzyzx Nonexistent")
    with pytest.raises(ReadArgError) as several:
        companies("Siemens Energy")
    assert str(several.value) == 'Which company do you mean by "Siemens Energy"? SIEMENS ENERGY N AG, SIEMENS ENERGY INDIA LTD'


def test_one_known_word_does_not_make_two_companies_one(pg):  # "Eli Lilly and Pfizer" must not become Pfizer alone
    _company("ELI LILLY", "LLY")
    pfizer = _company("PFIZER", "PFE")
    assert companies("Pfizer") == [pfizer]
    for typed in ("Eli Lilly & Pfizer", "Eli Lilly and Pfizer and please", "Foobar Pfizer"):
        with pytest.raises(ReadArgError):
            companies(typed)


def test_a_company_name_that_is_a_whole_word_of_one_candidate_wins(pg):  # AC-7
    eon = _company("E.ON SE", "EOAN")
    _company("AEON CO LTD", "AEON")
    _company("LEONARDO SPA", "LDO")
    assert companies("E.ON") == [eon]


@pytest.mark.parametrize("capability, args, label", [
    ("query_stewardship", {"company_ids": [""]}, "company"),
    ("query_themes", {"taxonomy_id": " "}, "theme"),
    ("query_stewardship", {"portfolio_id": ""}, "portfolio"),
])
def test_a_blank_name_fails_the_read_instead_of_the_request(pg, capability, args, label):  # review S1
    with pytest.raises(ReadArgError, match=f"^No {label} matches"):
        resolve_read_args(capability, args, WHO)


def test_a_merged_away_company_is_not_a_name_match_but_its_survivor_is(pg):  # review: empty duplicates
    from uuid import UUID

    from arp.db.companies import merge

    survivor = _company("Kinder Morgan Inc.", "KMI")
    shell = _company("KINDER MORGAN", "KINDER_SHELL")
    with transaction() as s:
        merge(s, UUID(survivor), UUID(shell))
    assert companies("Kinder Morgan") == [survivor]


def _portfolio(portfolio_id, name):
    with transaction() as s:
        s.add(PortfolioModel(portfolio_id=portfolio_id, name=name, tags=[]))


def test_names_in_holdings_filters_resolve_and_unknown_ones_say_so(pg):
    rwe, basf = _company("RWE AG", "RWE"), _company("BASF SE", "BAS")
    _portfolio("portfolio_dax", "DAX")

    def filters(**given):
        return resolve_read_args("aggregate_holdings", {"metric_id": "weight", "filters": given}, WHO)

    assert filters(company_id="RWE")["filters"] == {"company_id": rwe}
    assert filters(company_id=["RWE", "BASF SE"], portfolio_id="DAX", sector="Utilities")["filters"] == {
        "company_id": [rwe, basf], "portfolio_id": "portfolio_dax", "sector": "Utilities"}
    assert filters()["metric_id"] == "portfolio_weight_pct"
    with pytest.raises(ReadArgError, match='No company matches "Zzyzx Nonexistent".'):
        filters(company_id="Zzyzx Nonexistent")


def test_portfolio_names_resolve_in_both_argument_shapes(pg):  # AC-9, AC-23, AC-42
    _portfolio("portfolio_dax", "DAX (public ETF holdings, 2026-11-02)")
    _portfolio("portfolio_mdax", "MDAX (public ETF holdings, 2026-11-02)")
    _portfolio("portfolio_msci_world", "MSCI World (public ETF holdings, 2026-11-02)")
    _portfolio("portfolio_msci_em", "MSCI EM (public ETF holdings, 2026-11-02)")
    many = resolve_read_args("aggregate_holdings", {"portfolio_ids": ["DAX", "portfolio_mdax"], "metric_id": "waci"}, WHO)
    assert many["portfolio_ids"] == ["portfolio_dax", "portfolio_mdax"]
    assert resolve_read_args("query_stewardship", {"portfolio_id": "DAX"}, WHO)["portfolio_id"] == "portfolio_dax"
    with pytest.raises(ReadArgError) as several:
        resolve_read_args("query_stewardship", {"portfolio_id": "MSCI"}, WHO)
    assert str(several.value) == ('Which portfolio do you mean by "MSCI"? MSCI EM (public ETF holdings, 2026-11-02), '
                                  'MSCI World (public ETF holdings, 2026-11-02)')
    with pytest.raises(ReadArgError, match='No portfolio matches "Nope".'):
        resolve_read_args("query_stewardship", {"portfolio_id": "Nope"}, WHO)


def test_the_portfolios_line_lists_at_most_50_sorted_by_id(pg):  # AC-29, AC-30
    assert read_args.portfolios_line() == ""
    for i in range(51):
        _portfolio(f"p{i:02d}", f"Portfolio {i:02d}")
    line = read_args.portfolios_line()
    assert line.startswith("Portfolios: p00 = Portfolio 00; p01 = ") and line.endswith("p49 = Portfolio 49")


def test_the_themes_are_the_taxonomies_with_a_ratified_version(pg, monkeypatch):  # AC-29
    store = TaxonomyStore(pg)
    theme = ThemeDefinition(name="x", description="d", activities=[])
    ratified = store.create("Electrolyser makers", theme, DerivationMethod.MANUAL)
    store.ratify(ratified.taxonomy_id, 1, "t")
    store.create("Draft only", theme, DerivationMethod.MANUAL)
    monkeypatch.setattr(read_args, "TaxonomyStore", lambda *_a, **_k: store)
    assert read_args.stored_themes(Settings(_env_file=None)) == [(ratified.taxonomy_id, "Electrolyser makers")]


def test_the_user_prompt_prints_the_portfolio_and_theme_lines_after_the_context():  # AC-12, AC-13, AC-30
    prompt = user_prompt("q", {"workspace": "home"}, [], portfolios=[("portfolio_dax", "DAX")], themes=[("tax_e", "Electrolyser")])
    lines = prompt.splitlines()
    context = next(i for i, line in enumerate(lines) if line.startswith("Context: "))
    assert lines[context + 1:context + 3] == ["Portfolios: portfolio_dax = DAX", "Themes: tax_e = Electrolyser"]
    assert not any(line.startswith(("Portfolios:", "Themes:")) for line in user_prompt("q", {}, []).splitlines())
    assert names_line("Themes", []) == ""


def test_the_router_prompt_says_names_work_and_shows_enum_values():  # AC-14, AC-15
    prompt = system_prompt(False)
    assert "\nIn args, a company, portfolio, theme or metric may be given by its name; ARP resolves names to ids.\ncode:" in prompt
    line = next(x for x in prompt.splitlines() if x.startswith("describe_ontology: "))
    assert '"entity_kind":{"enum":[' in line and "null" not in line.split('"entity_kind"')[1].split("]")[0]


@pytest.mark.parametrize("later", [False, True])
def test_the_router_prompt_names_the_holdings_filters(later):
    assert ('"filters":{"type":"object","keys":["portfolio_id","company_id","sector","country","currency","asset_class"],'
            '"values":"string or list of strings"}') in system_prompt(False, later=later)


def test_a_short_name_never_becomes_another_company(pg):
    apple, eon = _company("Apple Inc.", "AAPL"), _company("E.ON SE", "EOAN")
    for name, uid in (("Apple Hospitality REIT, Inc.", "APLE"), ("EON Resources Inc.", "EONR"), ("Equus Total Return, Inc.", "EQS"),
                      ("DELTA AIR LINES", "DAL"), ("DELTA ELECTRONICS", "DELTA_TW")):
        _company(name, uid)
    assert companies("Apple", "EON", "apple inc") == [apple, eon, apple]
    with pytest.raises(ReadArgError, match='Which company do you mean by "Total"[?] Equus Total Return'):
        companies("Total")
    with pytest.raises(ReadArgError, match='Which company do you mean by "Delta"[?] DELTA AIR LINES, DELTA ELECTRONICS'):
        companies("Delta")


def test_two_companies_of_one_name_ask_unless_the_legal_form_is_typed(pg):
    german, _indian = _company("SIEMENS N AG", "SIE"), _company("SIEMENS LTD", "SIEM_IN")
    for name, uid in (("PORSCHE AUTOMOBIL HOLDING PREF", "PAH3"), ("DR ING HC F PORSCHE PRF AG", "P911")):
        _company(name, uid)
    assert companies("Siemens AG") == [german]
    for name in ("Siemens", "Porsche"):
        with pytest.raises(ReadArgError, match=f'Which company do you mean by "{name}"'):
            companies(name)


def test_a_typed_legal_form_is_not_dropped_when_one_company_is_left(pg):
    _company("MERCK & CO INC", "MRK")
    with pytest.raises(ReadArgError, match='Which company do you mean by "Merck KGaA"[?] MERCK & CO INC'):
        companies("Merck KGaA")


def test_a_company_found_by_its_securitys_name_is_offered(monkeypatch):
    hit = SimpleNamespace(id="m", name="Meta Platforms Inc", match_reason="security name")
    monkeypatch.setattr(read_args, "resolve_entities", lambda _req: SimpleNamespace(status="ambiguous", candidates=[hit]))
    with pytest.raises(ReadArgError) as asked:
        read_args.company_id("Instagram")
    assert asked.value.choice == {"typed": "Instagram", "names": ["Meta Platforms Inc"]}


def test_a_metric_from_a_field_of_an_object_type_says_so():
    from arp.domains.data_hub.semantic.metric_source import _preset_metrics

    by_id = {m.field_id: m for m in _preset_metrics()}
    assert (by_id["ws_hazardous_t"].object_type, by_id["na_waste_hazardous_t"].object_type) == ("waste", None)
