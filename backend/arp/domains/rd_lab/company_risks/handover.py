"""Opens a research folder from a thesis or from a company's risk. The agent starts there only when a person says so."""

from __future__ import annotations

from arp.domains.rd_lab.company_risks.contents import RiskCompany, RiskThesis
from arp.domains.rd_lab.company_risks.store import CompanyRiskStore, NotCollected, find_thesis
from arp.domains.rd_lab.research_folder.contents import Question
from arp.domains.rd_lab.research_folder.folder import About, ResearchFolder
from arp.domains.rd_lab.research_folder.store import ResearchFolderStore

_LONGEST_TITLE = 200


def research_thesis(risks: CompanyRiskStore, folders: ResearchFolderStore, risk: str, thesis_id: str, by: str) -> ResearchFolder:
    """The folder of the thesis; a second call finds the first one again."""
    thesis = find_thesis(risks.theses(risk), thesis_id)
    if thesis.folder_id:
        risks.decide_thesis(risk, thesis_id, "research", by)
        return folders.get(thesis.folder_id)
    companies = list(dict.fromkeys(e.company for e in thesis.evidence))
    folder = _open(folders, thesis.title, _question(thesis), companies, About(risk=risk, thesis_id=thesis_id), by)
    risks.decide_thesis(risk, thesis_id, "research", by, folder.folder_id)
    return folder


def _question(thesis: RiskThesis) -> str:
    said = "\n".join(f"- {e.company} ({e.side}): {e.quote}" for e in thesis.evidence)
    return f"Is this true, and what does it do to the cash flows and the value of these companies? {thesis.title}\n" \
           f"It would act on: {thesis.acts_on}\nFrom their annual reports:\n{said}"[:4000]


def research_company_risk(risks: CompanyRiskStore, folders: ResearchFolderStore, risk: str, company_id: str, by: str) -> ResearchFolder:
    overview = risks.overview()
    place, company = find_company(overview.companies, company_id)
    mention = next((m for m in risks.risk(risk).mentions if m.company == place), None)
    if mention is None:
        raise NotCollected(f"{company.name} does not name this risk.")
    name = next(c.name for c in overview.categories if c.key == risk)
    question = f'{company.name} names this risk in its annual report: "{mention.heading}" What would it do to the cash flows and the value of the company?'
    return _open(folders, f"{company.name}: {name}", question, [company.name], About(risk=risk, company_id=company_id), by)


def find_company(companies: list[RiskCompany], company_id: str) -> tuple[int, RiskCompany]:
    found = next(((i, c) for i, c in enumerate(companies) if c.company_id == company_id), None)
    if found is None:
        raise NotCollected("This company is not in the collection.")
    return found


def _open(folders: ResearchFolderStore, title: str, question: str, companies: list[str], about: About, by: str) -> ResearchFolder:
    folder = folders.create(title[:_LONGEST_TITLE], by, about)
    content = Question(question=question[:4000], companies=companies)
    return folders.save(folder.folder_id, "question", content.model_dump(mode="json"), 0, by)
