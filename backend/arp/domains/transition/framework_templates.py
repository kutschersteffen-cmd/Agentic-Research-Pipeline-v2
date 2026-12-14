"""Builder templates for new frameworks (spec design-studio-part2, decision 15): definitions only, with no barrier facts
and no ratings. The criteria belong to the template's first sector."""

from __future__ import annotations

from pydantic import BaseModel

from arp.domains.transition.frameworks import FrameworkPillars


class FrameworkTemplate(BaseModel):
    template_id: str
    name: str
    standards: list[str]
    sectors: list[str]
    unit: str
    pillars: FrameworkPillars


class FrameworkTemplateList(BaseModel):
    templates: list[FrameworkTemplate]


TEMPLATES = [
    {"template_id": "nature_biodiversity", "name": "Nature and biodiversity",
     "standards": ["ESRS E4", "TNFD LEAP Framework", "SBTN"],
     "sectors": ["Agriculture and food", "Mining and extractives", "Consumer goods", "Financial services"],
     "unit": "ha_eq",
     "pillars": {"regulation": ["Binding deforestation-free trade and land-use enforcement"],
                 "technology": ["Polygon geolocation and satellite MRV coverage"],
                 "demand": ["Verified deforestation-free and regenerative buyer offtake"],
                 "economics": ["Regenerative transition payback and farmer co-financing"]}},
    {"template_id": "critical_minerals", "name": "Critical minerals",
     "standards": ["EU Critical Raw Materials Act", "EU Battery Regulation (2023/1542)", "OECD Responsible Minerals Due Diligence"],
     "sectors": ["EV battery OEM", "Mining and refining", "Clean energy manufacturing"],
     "unit": "kt_mineral_eq",
     "pillars": {"regulation": ["Binding recycled-content and strategic permitting mandate"],
                 "technology": ["Commercial black-mass hydrometallurgical recovery rate"],
                 "demand": ["OEM diversified and low-cobalt or LFP adoption share"],
                 "economics": ["Regional refining and recycling cost premium vs. incumbent midstream"]}},
]
