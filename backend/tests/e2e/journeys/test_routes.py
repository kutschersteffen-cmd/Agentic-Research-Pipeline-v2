"""Every route of the app opens on the demo pack without a crash screen, a page error or an API answer >= 500 (B6-11).

The routes are those the audit walked (F2) and the pages added since: the tabs and every page with a demo-pack id. Before this, no E2E test opened
`#/transition`, `#/drivers`, `#/definitions`, `#/proxybeacon` or `#/whatif`, and the old screen list checked diagrams only.
"""

from tests.e2e.journeys.harness import RUN

KM = "50a8df2d-cffa-44f3-91e2-cee0f3f0b9cf"  # Kinder Morgan
OTHER = "7c3df530-407b-468c-9459-b0957ddeb6c8"
THEME = "theme_8990bf15d12a"  # electrolyser run of the pack
ROUTES = (
    "home inbox agent agent/refine agent?mode=presentation agent?mode=rfp "
    f"argus argus/new argus/desk argus/docs argus/glasbox argus/inspector argus/inspector/{RUN} argus/ledger/RWE argus/review "
    f"argus/review/{RUN} argus/run-review/{RUN} argus/run/{RUN} argus/runs "
    f"backgroundAgents companies companies/{KM} companies/{KM}/ledger companies/{KM}/stewardship companies/{KM}/transition "
    f"companies/{OTHER} dataHub definitions definitions/extraction/sch_transition_capex definitions/benchmarks designStrategy "
    "drivers drivers/drv_eu_cbam emergingThemes engagements engagements/universes feeds "
    f"issuer360 issuer360/{OTHER} issues library outputs portfolios portfolios/alerts portfolios/load portfolios/all/overview "
    "portfolios/portfolio_msci_world portfolios/portfolio_ai_big_data/holdings portfolios/portfolio_msci_world/allocation portfolios/portfolio_msci_world/esg "
    "portfolios/portfolio_msci_world/emissions portfolios/portfolio_msci_world/exclusions portfolios/portfolio_msci_world/engagement "
    "proxybeacon proxybeacon/analytics proxybeacon/ballots proxybeacon/corrections proxybeacon/lab proxybeacon/policy proxybeacon/shadow "
    "rdLab rdLab/graph rdLab/graph/new rdLab/activities rdLab/schema rdLab/companies rdLab/results "
    "rdLab/graph/tax_electrolyser_makers/1 rdLab/graph/extend/tax_electrolyser_makers/1 rdLab/graph/version/tax_electrolyser_makers/1 "
    "rdLab/activities/tax_electrolyser_makers/1 rdLab/schema/tax_electrolyser_makers/1 rdLab/companies/tax_electrolyser_makers/1 "
    "rdLab/results/tax_electrolyser_makers/1 "
    f"rdLab/new rdLab/match rdLab/match/{THEME} rdLab/match/{THEME}/review rdLab/match/{THEME}/results "
    f"review review/extraction/{RUN} review/theme/{THEME} search securityMaster smartSearch stewardiq stewardship "
    "stewardship/reporting stewardship/review taxonomy taxonomy/catalog taxonomy/new theme themes transition "
    "transition/benchmarks transition/company/isin_DE0007037129 transition/plans transition/reference "
    "transition/workbench transition/workbench/new transition/workbench/sch_transition_capex transitionBarrier transitionIntel whatif welcome "
    "taxonomy/graph/tax_electrolyser_makers/1 taxonomy/theme/tax_8456b34426f3"
).split()


# #/valueChain is left out: it answers 503 "not built" by design until value-chain data exists in the pack.


def test_every_route_opens(walk):
    w = walk("all-routes")
    w.shoot_all = False
    for route in ROUTES:

        @w.step(f"open #/{route}", fresh=True)
        def _(route=route):
            w.go(f"#/{route}", settle=500)
            return w.text()[:60]

    w.finish()
