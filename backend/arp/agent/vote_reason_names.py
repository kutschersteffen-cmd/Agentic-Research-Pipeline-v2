"""Short names for what a published reason says against a vote, by the first section of our guidelines that stands for it
(`vote_labels.named_sections`), in English and German."""
from __future__ import annotations

NAMES: dict[str, tuple[str, str]] = {
    "1.1.1": ("Conflicts of interest or financial problems", "Interessenkonflikte oder finanzielle Probleme"), "1.1.1.b": ("Climate reporting", "Klimaberichterstattung"),
    "1.1.1.c": ("No answer to dissenting shareholders", "Keine Reaktion auf Kritik der Aktionäre"), "1.1.1.d": ("Breach of international norms", "Verstoß gegen internationale Normen"),
    "1.1.1.e": ("Sustainability risks not managed", "Nachhaltigkeitsrisiken nicht gesteuert"), "1.1.1.f": ("No answer to our dialogue", "Keine Antwort auf unseren Dialog"),
    "1.1.1.g": ("Unequal voting rights", "Ungleiche Stimmrechte"), "1.1.2": ("Too little on the candidate", "Zu wenig Angaben zum Kandidaten"),
    "1.1.3": ("Candidate not qualified", "Kandidat nicht geeignet"), "1.1.4": ("Election as a block", "Blockwahl"), "1.1.5": ("Doubts about the past year", "Zweifel am vergangenen Jahr"),
    "1.1.6": ("Longer terms of office", "Längere Amtszeiten"), "1.1.7": ("Chair and CEO in one person", "Chair und CEO in einer Person"),
    "1.1.8": ("No cooling-off period", "Keine Karenzzeit"), "1.1.9": ("Too many mandates", "Zu viele Mandate"), "1.1.10": ("Missing committee", "Fehlender Ausschuss"),
    "1.1.11": ("Board not independent enough", "Board nicht unabhängig genug"), "1.1.11.b": ("Too few women on the board", "Zu wenige Frauen im Board"),
    "1.1.12": ("Committee not independent enough", "Ausschuss nicht unabhängig genug"), "1.1.13": ("No financial expert as audit chair", "Kein Finanzexperte an der Spitze des Prüfungsausschusses"),
    "1.1.14": ("No vote on a transaction", "Keine Abstimmung über eine Transaktion"), "1.1.15": ("Executive on a committee", "Geschäftsleitung im Ausschuss"),
    "1.1.16": ("Low attendance", "Geringe Teilnahme an Sitzungen"), "1.1.17": ("Conflict of interest not disclosed", "Interessenkonflikt nicht offengelegt"),
    "1.1.18": ("Chair not independent", "Vorsitz nicht unabhängig"), "1.1.19": ("Low support for pay ignored", "Geringe Zustimmung zur Vergütung übergangen"),
    "1.1.21": ("Too many former executives", "Zu viele frühere Vorstände"), "1.1.22": ("Decisions of the committee", "Entscheidungen des Ausschusses"),
    "1.1.23": ("Large shareholders over-represented", "Großaktionäre überrepräsentiert"),
    "1.2": ("Discharge for the past year", "Entlastung für das vergangene Jahr"), "1.2.5": ("Minority shareholders treated unfairly", "Minderheitsaktionäre benachteiligt"),
    "1.2.6": ("Discharge: sustainability risks", "Entlastung: Nachhaltigkeitsrisiken"), "1.2.8": ("Discharge as a block", "Entlastung im Block"),
    "1.2.10": ("Discharge: qualification or conflicts", "Entlastung: Eignung oder Interessenkonflikte"), "1.2.14": ("Discharge: interests of shareholders", "Entlastung: Interessen der Aktionäre"),
    "1.2.15": ("Discharge: board not independent enough", "Entlastung: Board nicht unabhängig genug"), "1.2.16": ("Discharge: attendance not disclosed", "Entlastung: Teilnahme nicht offengelegt"),
    "1.2.18": ("Discharge: pay not disclosed", "Entlastung: Vergütung nicht offengelegt"),
    "2.1.1": ("Pay system below best practice", "Vergütungssystem unter Best Practice"), "2.1.2": ("No clawback", "Keine Rückforderung (Clawback)"), "2.1.3": ("No malus", "Kein Malus"),
    "2.1.4": ("Link of pay to performance unclear", "Bezug zur Leistung unklar"), "2.1.5": ("No cap on pay", "Keine Obergrenze der Vergütung"),
    "2.1.6": ("One vote on two kinds of pay", "Eine Abstimmung über zwei Vergütungen"), "2.2": ("Pay not transparent", "Vergütung nicht transparent"),
    "2.2.2": ("Pay not shown by person", "Vergütung nicht je Person"), "2.2.3": ("Targets missing in variable pay", "Ziele der variablen Vergütung fehlen"),
    "2.3.1": ("Pay too high for the performance", "Vergütung zu hoch für die Leistung"), "2.3.2": ("Too much fixed pay", "Zu viel feste Vergütung"),
    "2.3.3": ("Long-term pay too short or too small", "Langfristige Vergütung zu kurz oder zu klein"), "2.3.4": ("Share pay tied to the price only", "Aktienvergütung nur am Kurs"),
    "2.3.5": ("Share plan dilutes too much", "Aktienplan verwässert zu stark"), "2.3.6": ("Executives hold too few shares", "Management hält zu wenige Aktien"),
    "2.4.1": ("New pay system no better", "Neues System nicht besser"), "2.4.2": ("Targets changed afterwards", "Ziele nachträglich geändert"), "2.4.3": ("Special payments", "Sonderzahlungen"),
    "2.4.4": ("Pay plan changed without a vote", "Vergütungsplan ohne Abstimmung geändert"), "2.4.6": ("Fees of non-executives too high", "Honorare des Aufsichtsgremiums zu hoch"),
    "2.4.7": ("Fees of non-executives not disclosed", "Honorare des Aufsichtsgremiums nicht offengelegt"), "2.4.8": ("Variable pay for non-executives", "Variable Vergütung für das Aufsichtsgremium"),
    "3.1": ("Accounts late or incomplete", "Abschluss spät oder unvollständig"), "3.2.1": ("Doubts about the audit report", "Zweifel am Prüfbericht"), "3.2.2": ("Auditor not named", "Prüfer nicht genannt"),
    "3.2.3": ("Advice by the auditor not disclosed", "Beratung durch den Prüfer nicht offengelegt"), "3.2.4": ("Auditor not independent", "Prüfer nicht unabhängig"),
    "3.2.5": ("Audit fees not split", "Prüfungshonorare nicht getrennt"), "3.2.6": ("Too much advice by the auditor", "Zu viel Beratung durch den Prüfer"),
    "3.2.7": ("Lead auditor too long in office", "Verantwortlicher Prüfer zu lange im Amt"), "3.2.8": ("Auditor too long in office", "Prüfer zu lange im Amt"),
    "3.2.10": ("Change of auditor not explained", "Prüferwechsel nicht erklärt"),
    "4.2": ("New shares", "Neue Aktien"), "4.2.1": ("Shares with multiple votes", "Mehrstimmrechte"), "4.2.5": ("New shares as a defence", "Neue Aktien zur Abwehr"),
    "4.2.7": ("Too many shares without subscription rights", "Zu viele Aktien ohne Bezugsrecht"), "4.2.8": ("Too many shares with subscription rights", "Zu viele Aktien mit Bezugsrecht"),
    "4.3": ("Terms of the buyback", "Bedingungen des Rückkaufs"), "4.3.3": ("Buyback as a defence", "Rückkauf zur Abwehr"), "4.3.4": ("Buyback too expensive", "Rückkauf zu teuer"),
    "4.3.5": ("Buyback too large", "Rückkauf zu groß"), "5": ("Climate plan", "Klimaplan"), "6": ("Articles weaken shareholder rights", "Satzung schwächt Aktionärsrechte"),
    "6.1.2": ("Change of the articles not explained", "Satzungsänderung nicht erklärt"), "6.1.7": ("Term of office too long", "Amtszeit zu lang"),
    "6.1.8": ("High bar for a special meeting", "Hohe Hürde für außerordentliche Versammlung"), "7": ("Transaction", "Transaktion"), "7.1": ("Takeover defences", "Abwehr von Übernahmen"),
    "7.2.2": ("Too little on the transaction", "Zu wenig Angaben zur Transaktion"), "7.2.6": ("Merger weakens shareholders", "Fusion schwächt Aktionäre"),
    "8": ("Related parties", "Nahestehende Personen"), "9": ("Shareholder proposal on governance", "Aktionärsantrag zu Governance"),
    "9.2": ("Social or environmental proposal", "Antrag zu Umwelt oder Sozialem"), "9.3": ("Climate proposal", "Klimaantrag"),
}  # fmt: skip


def name(section: str, german: bool) -> str:
    return NAMES[section][german]
