/** Client-side Public Disclosure Language Guard mirroring backend/arp/compliance/disclosure_guard.py.
 * Provides instant, zero-latency BLOCK / WARN detection before copying, printing, or exporting briefs. */
import type { AgentTurn } from "../types";

export interface DisclosureFinding {
  ruleId: string;
  category: string;
  severity: "BLOCK" | "WARN";
  matchedText: string;
  reason: string;
  suggestion: string;
}

export interface DisclosureScanResult {
  findings: DisclosureFinding[];
  hasBlock: boolean;
  hasWarn: boolean;
}

interface Rule {
  ruleId: string;
  category: string;
  severity: "BLOCK" | "WARN";
  pattern: RegExp;
  reason: string;
  suggestion: string;
}

const RULES: readonly Rule[] = [
  {
    ruleId: "acting_in_concert",
    category: "Acting in Concert / Antitrust",
    severity: "BLOCK",
    pattern: /\b(acting\s+in\s+concert|coordinated\s+(?:our\s+)?(?:vot(?:e|es|ing)|engagement|campaign|escalation)|coordinat(?:ed|ing)\s+with\s+other\s+(?:investors|shareholders|asset\s+managers)|joint(?:ly)?\s+(?:vot(?:ed|ing)|escalat(?:ed|ing|ion)|campaign)|pool(?:ed|ing)\s+(?:our\s+)?voting\s+rights|shared\s+voting\s+instruction|agreed\s+with\s+other\s+(?:investors|shareholders)\s+to\s+vote|gemeinsames\s+Handeln|abgestimmtes\s+Verhalten|gemeinsame\s+Stimmrechtsausübung)\b/gi,
    reason: "Implies coordinated voting or acting in concert (§ 34 WpHG / § 30 WpÜG / US Antitrust risk).",
    suggestion: "State independent decision-making: 'We participated in industry dialogue and reached our voting and engagement decisions independently.'",
  },
  {
    ruleId: "sole_or_implied_causality",
    category: "Sole / Implied Causality",
    severity: "BLOCK",
    pattern: /\b(following\s+our\s+(?:engagement|dialogue|meeting|letter|escalation|vote)|after\s+we\s+(?:engaged|met\s+with|wrote\s+to|voted\s+against)|subsequent\s+to\s+our\s+(?:engagement|dialogue|meeting|escalation)|in\s+response\s+to\s+our\s+(?:engagement|dialogue|vote|letter|escalation)|as\s+a\s+result\s+of\s+our\s+(?:engagement|dialogue|vote|stewardship|escalation)|because\s+we\s+(?:engaged|voted\s+against|escalated)|our\s+(?:engagement|dialogue|vote|stewardship)\s+(?:led\s+to|resulted\s+in|caused|drove|forced|secured|achieved|delivered)\b|we\s+(?:forced|compelled|convinced|persuaded|caused|pushed|got)\s+(?:the\s+)?(?:company|issuer|board|management)\s+to\b|infolge\s+unseres\s+Engagements|durch\s+unser\s+Engagement\s+(?:erreicht|bewirkt|erzwungen)|wir\s+haben\s+(?:das\s+Unternehmen|den\s+Vorstand)\s+(?:gezwungen|dazu\s+gebracht))\b/gi,
    reason: "Asserts sole or post-hoc implied causality between stewardship activity and a corporate decision.",
    suggestion: "Separate our activity from the company's independent public action: 'We raised [topic] during our [period] engagement. Separately, in [period] the company publicly announced [change].'",
  },
  {
    ruleId: "mnpi_or_confidential",
    category: "MNPI / Confidential Information",
    severity: "BLOCK",
    pattern: /\b(off[\s-]the[\s-]record|(?:privately|confidentially)\s+(?:told|informed|confirmed|shared\s+with|committed\s+to)\s+us|confidential\s+(?:board|management|meeting)\s+(?:feedback|commitment|information|details|plan)|ahead\s+of\s+(?:the\s+)?(?:public\s+)?announcement|before\s+(?:it\s+was|the\s+company)\s+publicly\s+announced|non[\s-]public\s+(?:commitment|information|plan|guidance|disclosure)|material\s+non[\s-]public|inside\s+information)\b/gi,
    reason: "References confidential dialogue, off-the-record feedback, or potential MNPI unsuitable for external disclosure.",
    suggestion: "Cite only publicly disclosed company statements or aggregate, non-attributed thematic progress.",
  },
  {
    ruleId: "group_independence_conflict",
    category: "Group Independence / Conflict of Interest",
    severity: "BLOCK",
    pattern: /\b(voted\s+in\s+line\s+with\s+(?:Deutsche\s+Bank|our\s+parent)|aligned\s+(?:our\s+vote|voting)\s+with\s+(?:Deutsche\s+Bank|our\s+parent)|supported\s+our\s+parent\s+(?:bank|company|group)|voted\s+on\s+DWS\s+shares)\b/gi,
    reason: "Conflicts with DWS voting independence and conflict-of-interest walls.",
    suggestion: "State that DWS exercises voting rights independently under its Corporate Governance & Proxy Voting Policy.",
  },
  {
    ruleId: "guarantee_or_absolute",
    category: "Guarantees & Absolutes",
    severity: "WARN",
    pattern: /\b(guarantees?|guaranteed|100%\s+(?:ESG|sustainable|compliant|aligned)|zero\s+(?:controversy|controversies|carbon|emissions\s+risk)|always\s+votes?\s+(?:against|for)|never\s+invests?\s+in|ensures?\s+(?:that\s+)?(?:all|every|full|100%|zero|outperformance|returns|compliance)|risk[\s-]free|garantiert(?:e|en)?|stimmt\s+immer\s+(?:gegen|für))\b/gi,
    reason: "Absolute or guarantee phrasing creates legal/regulatory misrepresentation risk.",
    suggestion: "Use qualified, policy-anchored language: 'under our policy we generally expect / typically vote against, subject to case-by-case assessment.'",
  },
  {
    ruleId: "activist_or_non_financial",
    category: "Activist / Non-Financial Framing",
    severity: "WARN",
    pattern: /\b(save\s+the\s+planet|activist\s+(?:investor|campaign|stance)|boycott(?:ing|ed)?|punish(?:ing|ed)?\s+(?:the\s+)?(?:company|issuer|board|management)|moral\s+(?:imperative|obligation|duty)|political\s+agenda)\b/gi,
    reason: "Non-financial or activist framing conflicts with fiduciary duty and financial materiality standards.",
    suggestion: "Frame stewardship in terms of long-term financial value, governance risk management, and fiduciary duty.",
  },
  {
    ruleId: "impact_superlative",
    category: "Unsubstantiated Impact / Superlatives",
    severity: "WARN",
    pattern: /\b((?:proven|measurable)\s+real[\s-]world\s+impact|real[\s-]world\s+impact|best[\s-]in[\s-]class\s+(?:stewardship|governance|esg)|industry[\s-]leading\s+(?:stewardship|voting|engagement)|carbon[\s-]neutral\s+portfolio|proven\s+impact)\b/gi,
    reason: "Unsubstantiated impact or superlative claim triggers anti-greenwashing scrutiny.",
    suggestion: "Report verifiable activity metrics (meetings held, votes cast, milestones tracked) without unverified impact superlatives.",
  },
  {
    ruleId: "management_instruction",
    category: "Management Instruction / Micromanagement",
    severity: "WARN",
    pattern: /\b(we\s+(?:instructed|directed|ordered|demanded\s+that)\s+(?:the\s+)?(?:company|issuer|board|management|CEO|CFO)|we\s+told\s+(?:the\s+)?(?:CEO|CFO|board|management)\s+to\b)\b/gi,
    reason: "Implies directing day-to-day corporate management rather than exercising minority shareholder stewardship.",
    suggestion: "Use 'we communicated our expectations regarding...' or 'we shared our governance perspective on...'.",
  },
];

export function scanDisclosureText(text: string): DisclosureScanResult {
  if (!text || !text.trim()) return { findings: [], hasBlock: false, hasWarn: false };
  const findings: DisclosureFinding[] = [];
  const seen = new Set<string>();
  for (const rule of RULES) {
    rule.pattern.lastIndex = 0;
    let match: RegExpExecArray | null;
    while ((match = rule.pattern.exec(text)) !== null) {
      const matchedText = match[0].replace(/\s+/g, " ").trim();
      const key = `${rule.ruleId}:${matchedText.toLowerCase()}`;
      if (seen.has(key)) continue;
      seen.add(key);
      findings.push({
        ruleId: rule.ruleId,
        category: rule.category,
        severity: rule.severity,
        matchedText,
        reason: rule.reason,
        suggestion: rule.suggestion,
      });
    }
  }
  findings.sort((a, b) => (a.severity === "BLOCK" ? 0 : 1) - (b.severity === "BLOCK" ? 0 : 1));
  return {
    findings,
    hasBlock: findings.some((f) => f.severity === "BLOCK"),
    hasWarn: findings.some((f) => f.severity === "WARN"),
  };
}

function collectTurnStrings(turn: AgentTurn): string[] {
  const texts: string[] = [];
  if (typeof turn.narrative === "string" && turn.narrative.trim()) texts.push(turn.narrative);
  const res = turn.result;
  if (typeof res === "string" && res.trim()) {
    texts.push(res);
  } else if (Array.isArray(res)) {
    for (const row of res.slice(0, 100)) {
      if (row && typeof row === "object" && !Array.isArray(row)) {
        for (const v of Object.values(row as Record<string, unknown>)) {
          if (typeof v === "string" && v.trim()) texts.push(v);
        }
      }
    }
  } else if (res && typeof res === "object") {
    const obj = res as Record<string, unknown>;
    if (typeof obj.answer_text === "string" && obj.answer_text.trim()) texts.push(obj.answer_text);
    for (const val of Object.values(obj)) {
      if (Array.isArray(val)) {
        for (const row of val.slice(0, 100)) {
          if (row && typeof row === "object" && !Array.isArray(row)) {
            for (const v of Object.values(row as Record<string, unknown>)) {
              if (typeof v === "string" && v.trim()) texts.push(v);
            }
          }
        }
      }
    }
  }
  return texts;
}

export function scanTurnDisclosure(turn: AgentTurn): DisclosureScanResult {
  return scanDisclosureText(collectTurnStrings(turn).join("\n"));
}
