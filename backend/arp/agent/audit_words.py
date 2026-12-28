"""The fixed words of an audit trail in English and German (spec agent-audit-trail)."""
from __future__ import annotations

from typing import Any

from arp.agent.vote_answer import REASONS as ASKED_REASONS
from arp.agent.vote_answer import SUBJECTS
from arp.agent.vote_reason_names import NAMES as REASONS

Pair = tuple[str, str]  # English, German

METHODS: dict[str, Pair] = {
    "market_value": ("Added up the market value of the holdings.", "Die Marktwerte der Positionen addiert."),
    "weight": ("Divided the market value of the holdings by the market value of the whole portfolio, times 100.",
               "Den Marktwert der Positionen durch den Marktwert des ganzen Portfolios geteilt, mal 100."),
    "sum": ("Added up {metric}, each company once. Companies without a value are left out.",
            "{metric} addiert, jedes Unternehmen einmal. Unternehmen ohne Wert bleiben außen vor."),
    "ratio_of_sums": ("Added up {top} and {bottom} over the companies that have both, then divided the first sum by the second.",
                      "{top} und {bottom} über die Unternehmen addiert, die beide Werte haben, dann die erste Summe durch die zweite geteilt."),
    "weighted_average": ("Average of {metric}, weighted by market value: value times market value, added up, divided by the market value of the holdings that have a value.",
                         "Mit dem Marktwert gewichteter Durchschnitt von {metric}: Wert mal Marktwert, addiert, geteilt durch den Marktwert der Positionen mit einem Wert."),
    "financed_emissions": ("Financed emissions after PCAF: market value in EUR million divided by enterprise value in EUR million, times Scope 1 plus Scope 2, added up over the holdings that have all three values.",
                           "Finanzierte Emissionen nach PCAF: Marktwert in Mio. EUR geteilt durch Unternehmenswert in Mio. EUR, mal Scope 1 plus Scope 2, addiert über alle Positionen mit allen drei Werten."),
    "count": ("Counted the holdings.", "Die Positionen gezählt."),
    "compare_companies": ("Put the values of {in_scope} companies side by side, one source per company, and ranked the {matching} that have a value for {metric} and meet every limit.",
                          "Die Werte von {in_scope} Unternehmen nebeneinander gestellt, je Unternehmen aus einer Quelle, und die {matching} gereiht, die einen Wert für {metric} haben und jede Grenze einhalten."),
    "key_figures": ("Worked out the key figures from the stored values in the table: {formulas}.", "Die Kennzahlen aus den gespeicherten Werten in der Tabelle berechnet: {formulas}."),
    "yearly_change": ("Compared each figure with the year before: the figure divided by that of the year before, minus 1, times 100.",
                      "Jede Kennzahl mit dem Vorjahr verglichen: der Wert geteilt durch den Wert des Vorjahres, minus 1, mal 100."),
    "count_votes": ("Counted the votes in the table. 1 means yes, 0 means no.", "Die Stimmen in der Tabelle gezählt. 1 heißt ja, 0 heißt nein."),
    "count_reasons": ("Matched the stored reason of each vote against management to our voting guidelines and counted each guideline. A vote with several reasons has several rows.",
                      "Den gespeicherten Grund jeder Stimme gegen das Management unseren Abstimmungsrichtlinien zugeordnet und je Richtlinie gezählt. Eine Stimme mit mehreren Gründen hat mehrere Zeilen."),
}  # fmt: skip
LIST_ONLY: Pair = ("Listed the stored records as they are. Nothing was calculated.", "Die gespeicherten Einträge gelistet, wie sie sind. Es wurde nichts berechnet.")
SEARCHED: Pair = ("Searched the text of the stored reports for these words. The best passages come first.",
                  "Den Text der gespeicherten Berichte nach diesen Wörtern durchsucht. Die besten Stellen stehen vorn.")

READS: dict[str, Pair] = {
    "aggregate_holdings": ("Read the holdings", "Positionen gelesen"), "query_facts": ("Read company values", "Unternehmenswerte gelesen"),
    "query_companies": ("Compared companies", "Unternehmen verglichen"), "query_votes": ("Read the votes", "Abstimmungen gelesen"),
    "query_stewardship": ("Read the engagements", "Engagements gelesen"), "query_stewardship_policy": ("Read the stewardship policy", "Stewardship-Richtlinie gelesen"),
    "query_stewardship_brief": ("Read the stewardship record", "Stewardship-Übersicht gelesen"), "query_voice_ledger": ("Read the engagement results", "Engagement-Ergebnisse gelesen"),
    "query_themes": ("Read the themes", "Themen gelesen"), "query_theme_graph": ("Read the theme graph", "Themen-Graph gelesen"),
    "query_operations": ("Read the runs and reviews", "Läufe und Prüfungen gelesen"), "query_transition_plan": ("Read the transition plan assessment", "Bewertung des Übergangsplans gelesen"),
    "search_sections": ("Searched the reports", "Berichte durchsucht"), "resolve_entities": ("Looked up the names", "Namen nachgeschlagen"),
    "driver_impact": ("Read the theme drivers", "Treiber der Themen gelesen"), "read_annual_report": ("Read the annual report", "Geschäftsbericht gelesen"),
    "list_filings": ("Listed the SEC filings", "SEC-Meldungen gelistet"),
}  # fmt: skip

LABELS: dict[str, Pair] = {
    "all": ("All", "Gesamt"), "median": ("Median", "Median"), "total": ("Total", "Summe"), "group": ("Group", "Gruppe"), "portfolio": ("Portfolio", "Portfolio"),
    "security": ("Security", "Wertpapier"), "company": ("Company", "Unternehmen"), "holdings_date": ("Holdings date", "Datum der Positionen"),
    "market_value_eur": ("Market value, EUR", "Marktwert, EUR"), "value": ("Stored value", "Gespeicherter Wert"), "unit": ("Unit", "Einheit"),
    "period_end": ("Period end", "Periodenende"), "source": ("Source", "Quelle"), "trust": ("Trust level", "Vertrauensstufe"), "amount": ("Counted amount", "Gezählter Betrag"),
    "counted_market_value": ("Counted market value", "Gezählter Marktwert"), "product": ("Value times market value", "Wert mal Marktwert"),
    "evic_eur_million": ("Enterprise value, EUR million", "Unternehmenswert, Mio. EUR"), "scope_1_tco2e": ("Scope 1, tCO2e", "Scope 1, tCO2e"),
    "scope_2_tco2e": ("Scope 2, tCO2e", "Scope 2, tCO2e"), "financed_tco2e": ("Financed emissions, tCO2e", "Finanzierte Emissionen, tCO2e"), "rank": ("Rank", "Rang"),
    "year": ("Year", "Jahr"), "meeting_date": ("Meeting date", "Datum der Versammlung"), "meeting_type": ("Meeting type", "Art der Versammlung"), "item": ("Item", "Nr."),
    "proposal": ("Proposal", "Vorschlag"), "subject": ("Subject", "Thema"), "management": ("Management recommends", "Management empfiehlt"), "vote": ("Vote", "Stimme"),
    "against_management": ("Against management", "Gegen das Management"), "with_reason": ("Reason stored", "Grund gespeichert"),
    "with_published_reason": ("With a reason", "Davon begründet"), "names_reason": ("Names the reason", "Nennt den Grund"),
    "without_reason": ("No reason stored", "Kein Grund gespeichert"), "without_published_reason": ("No reason stored", "Kein Grund gespeichert"),
    "no_reason": ("No reason stored", "Kein Grund gespeichert"), "no_section": ("Reason names none of our rules", "Grund nennt keine unserer Regeln"),
    "against_share": ("Share against management, %", "Anteil gegen das Management, %"), "meetings": ("Meetings", "Hauptversammlungen"),
    "first_of_meeting": ("First vote of its meeting", "Erste Stimme der Versammlung"), "group_subject": ("Company and subject", "Unternehmen und Thema"),
    "part_board": ("Board", "Board"), "part_committees": ("Committees", "Ausschüsse"), "part_chair_and_ceo": ("Combined chair and CEO", "Chair und CEO in einer Person"),
    "counted_vote": ("Counts as a vote", "Zählt als Stimme"), "section": ("Section of our guidelines", "Abschnitt unserer Richtlinien"), "guideline": ("Reason", "Grund"),
    "only_reason": ("Only reason", "Einziger Grund"), "group_guideline": ("Company and reason", "Unternehmen und Grund"),
    "votes": ("Votes", "Stimmen"), "rationale": ("Rationale", "Begründung"), "item_id": ("Record id", "Kennung"), "earlier value": ("Earlier value", "Früherer Wert"),
    "divisor": ("Divisor", "Teiler"), "period": ("period end", "Periodenende"), "document": ("Document", "Dokument"), "page": ("Page", "Seite"), "quote": ("Passage", "Textstelle"),
    "input": ("Input", "Eingang"), "input_year": ("Fiscal year of the input", "Geschäftsjahr des Eingangs"), "input_value": ("Value of the input", "Wert des Eingangs"),
    "key_figure": ("Key figure", "Kennzahl"), "worked out": ("Value worked out by ARP", "Von ARP berechneter Wert"),
    "heading": ("Section", "Abschnitt"), "text": ("Passage", "Textstelle"),
    # what a read was asked for
    "company_ids": ("Companies", "Unternehmen"), "companies": ("Companies", "Unternehmen"), "portfolio_ids": ("Portfolios", "Portfolios"), "portfolio_id": ("Portfolio", "Portfolio"),
    "metric_id": ("Figure", "Kennzahl"), "field_ids": ("Figures", "Kennzahlen"), "columns": ("Figures", "Kennzahlen"), "aggregation": ("Calculation", "Berechnung"),
    "group_by": ("Grouped by", "Gruppiert nach"), "filters": ("Only", "Nur"), "top_n": ("Largest shown", "Größte gezeigt"), "as_of": ("As of", "Stand"),
    "date_from": ("From", "Von"), "date_to": ("To", "Bis"), "category": ("Category", "Kategorie"), "reason": ("Reason looked for", "Gesuchter Grund"),
    "limit": ("Rows shown at most", "Höchstens gezeigte Zeilen"), "order": ("Order", "Reihenfolge"), "sectors": ("Sectors", "Sektoren"), "countries": ("Countries", "Länder"),
    "fiscal_year": ("Fiscal year", "Geschäftsjahr"), "query": ("Words searched", "Gesuchte Wörter"), "doc_types": ("Kinds of document", "Arten von Dokumenten"),
    "trust_floor": ("Lowest trust level", "Niedrigste Vertrauensstufe"), "sort_column": ("Ranked by column", "Gereiht nach Spalte"),
}  # fmt: skip

TRUST: dict[str, Pair] = {
    "published": ("published values only", "nur veröffentlichte Werte"),
    "accepted": ("reviewed values, filed figures and data providers; no estimates, no unreviewed values",
                 "geprüfte Werte, eingereichte Zahlen und Datenanbieter; keine Schätzungen, keine ungeprüften Werte"),
    "include_unreviewed": ("also values that nobody has reviewed", "auch Werte, die niemand geprüft hat"),
    "include_proxies": ("also estimates", "auch Schätzungen"), "include_simulated": ("also simulated values", "auch simulierte Werte"),
}  # fmt: skip

BY: dict[str, Pair] = {  # who worked in a step, so that facts, calculations and a model's text are told apart
    "person": ("Person", "Mensch"), "rule": ("Fixed rule, no language model", "Feste Regel, kein Sprachmodell"), "model": ("Language model", "Sprachmodell"),
    "database": ("Stored data and fixed arithmetic", "Gespeicherte Daten und feste Rechnung"), "sandbox": ("Program code in the sandbox", "Programmcode in der Sandbox"),
}  # fmt: skip


class Words:
    """Says a text in the language of the question."""

    def __init__(self, german: bool) -> None:
        self.german = german

    def __call__(self, english: str, german: str) -> str:
        return german if self.german else english

    def pair(self, pair: Pair) -> str:
        return pair[self.german]

    def label(self, key: str) -> str:
        """A column or an argument; "value 1 unit" of a comparison keeps its number."""
        if key in LABELS:
            return self.pair(LABELS[key])
        if key in REASONS:
            return self.pair(REASONS[key])
        if key in ASKED_REASONS:
            words = ASKED_REASONS[key][not self.german]  # German first there
            return words[0].upper() + words[1:]
        for side in ("earlier value", "worked out", "divisor", "value"):
            if key.startswith(f"{side} ") and (rest := key[len(side) + 1 :].split(" "))[0].isdigit():
                named = self.label(side) + (f" {rest[0]}" if rest[0] != "1" else "")
                return f"{named}, {self.label(rest[1])}" if len(rest) > 1 else named
        plain = key.replace("_", " ").strip()
        return plain[:1].upper() + plain[1:]

    def figure(self, label: str) -> str:
        """The label of a figure, on its own or after a company, a year or a reason."""
        about, _, what = label.rpartition(": ")
        return f"{self.pair(REASONS[about]) if about in REASONS else self._subject(about)}: {self.label(what)}" if about else self.label(what)

    def _subject(self, text: str) -> str:
        """A subject of votes, alone or after a company, else the text as it is."""
        company, _, subject = text.rpartition(": ")
        if subject not in SUBJECTS:
            return text
        said = SUBJECTS[subject][not self.german]  # German first there
        return f"{company}: {said[0].upper()}{said[1:]}" if company else said[0].upper() + said[1:]

    def value(self, column: str, value: Any) -> Any:
        """A cell; the reasons of a vote are stored as sections of our guidelines, alone or after a company."""
        if column in ("subject", "group_subject"):
            return self._subject(str(value))
        if column not in ("guideline", "group_guideline"):
            return value
        company, _, section = str(value).rpartition(": ")
        return f"{company}: {self.label(section)}" if company else self.label(section)

    def method(self, key: str, facts: dict[str, Any]) -> str:
        return self.pair(METHODS[key]).format(**{k: v for k, v in facts.items() if v is not None} | {"metric": facts.get("metric") or ""})
