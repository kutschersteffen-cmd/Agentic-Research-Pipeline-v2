// The ready-made rules of the formula editor (spec rule-formulas, "The 15 ready-made rules"). Fields stand by name, because every
// schema has its own ids.

/** Values by field name; `@-1` is a year earlier, `@all` every row of the field, `?question` the answer to a question. */
type Values = Record<string, number | boolean | number[]>;
export interface ReadyRule {
  name: string;
  /** The field the rule is checked at. */
  at: string;
  formula: string;
  onlyIf?: string;
  sectors?: string;
  /** A missing value goes to Review. */
  missingToReview?: boolean;
  examples: [expect: "kept" | "broken", values: Values][];
}

const PER_MWH = "Emissions per MWh";
const EXPLAINED = "Does the report explain the change by a restatement or an acquisition?";
const FIRM = "Is the coal exit a firm commitment, not an ambition?";
const lastFive = (values: number[]): Values => Object.fromEntries(values.map((v, i) => [i < 4 ? `${PER_MWH}@-${4 - i}` : PER_MWH, v]));

export const READY_RULES: ReadyRule[] = [
  {
    name: "Emissions add up", at: "Total emissions", formula: "about([Total emissions], [Scope 1] + [Scope 2] + [Scope 3], 2 %)",
    examples: [
      ["kept", { "Total emissions": 111_200_000, "Scope 1": 16_500_000, "Scope 2": 1_800_000, "Scope 3": 92_900_000 }],
      ["broken", { "Total emissions": 90_000_000, "Scope 1": 16_500_000, "Scope 2": 1_800_000, "Scope 3": 92_900_000 }],
    ],
  },
  {
    name: "Jump against last year, unless explained", at: "Scope 1",
    formula: `abs([Scope 1] - year_before([Scope 1])) <= 0.5 * year_before([Scope 1]) or answer("${EXPLAINED}")`,
    examples: [
      ["broken", { "Scope 1": 25_000_000, "Scope 1@-1": 10_000_000, [`?${EXPLAINED}`]: false }],
      ["kept", { "Scope 1": 25_000_000, "Scope 1@-1": 10_000_000, [`?${EXPLAINED}`]: true }],
      ["kept", { "Scope 1": 11_000_000, "Scope 1@-1": 10_000_000 }],
    ],
  },
  {
    name: "Parts do not exceed the total, even if one is missing", at: "Total capacity",
    formula: "sum_found([Coal capacity], [Gas capacity], [Wind capacity]) <= [Total capacity] * 1.02",
    examples: [["kept", { "Coal capacity": 3000, "Total capacity": 10_000 }], ["broken", { "Coal capacity": 3000, "Gas capacity": 8000, "Total capacity": 10_000 }]],
  },
  {
    name: "Land follows from last year", at: "Disturbed land",
    formula: "about([Disturbed land], year_before([Disturbed land]) + [Newly disturbed land] - [Restored land], 5 %)",
    examples: [
      ["kept", { "Disturbed land": 11_200, "Disturbed land@-1": 10_000, "Newly disturbed land": 1500, "Restored land": 400 }],
      ["broken", { "Disturbed land": 16_000, "Disturbed land@-1": 10_000, "Newly disturbed land": 1500, "Restored land": 400 }],
    ],
  },
  {
    name: "Wrong by a factor of 1,000", at: "Revenue",
    formula: "not 500 <= [Revenue] / [Taxonomy turnover] <= 2000 and not 500 <= [Taxonomy turnover] / [Revenue] <= 2000",
    examples: [["kept", { Revenue: 59_700_000_000, "Taxonomy turnover": 59_600_000_000 }], ["broken", { Revenue: 59_700_000_000, "Taxonomy turnover": 59_700_000_000_000 }]],
  },
  {
    name: "Emissions per MWh fit, utilities only", at: PER_MWH, formula: "about([Emissions per MWh], [Scope 1] / [Power generation], 5 %)", sectors: "351",
    examples: [
      ["kept", { [PER_MWH]: 0.4, "Scope 1": 40_000_000, "Power generation": 100_000_000 }],
      ["broken", { [PER_MWH]: 0.4, "Scope 1": 60_000_000, "Power generation": 100_000_000 }],
    ],
  },
  {
    name: "Stated yearly cut fits the target", at: "Stated yearly cut",
    formula: "about([Stated yearly cut], (1 - (1 - [Target reduction] / 100) ^ (1 / ([Target year] - [Base year]))) * 100, 0.5)",
    examples: [
      ["kept", { "Stated yearly cut": 6.1, "Target reduction": 50, "Target year": 2030, "Base year": 2019 }],
      ["broken", { "Stated yearly cut": 9, "Target reduction": 50, "Target year": 2030, "Base year": 2019 }],
    ],
  },
  {
    name: "Claimed progress is visible in the numbers", at: PER_MWH, formula: "falls([Emissions per MWh], 5)", onlyIf: "[Claims progress] = yes", missingToReview: true,
    examples: [
      ["kept", { "Claims progress": true, ...lastFive([0.52, 0.5, 0.47, 0.44, 0.4]) }],
      ["broken", { "Claims progress": true, ...lastFive([0.4, 0.41, 0.4, 0.42, 0.43]) }],
    ],
  },
  {
    name: "Segments add up to the group", at: "Revenue", formula: "about(total([Segment revenue]), [Revenue], 1 %)",
    examples: [
      ["kept", { "Segment revenue@all": [60_000_000_000, 40_500_000_000], Revenue: 100_000_000_000 }],
      ["broken", { "Segment revenue@all": [60_000_000_000], Revenue: 100_000_000_000 }],
    ],
  },
  {
    name: "Coal exit is promised, not only an aim", at: "Coal exit year", formula: `[Coal exit year] <= 2030 and answer("${FIRM}")`, onlyIf: "[Claims a coal exit] = yes",
    examples: [
      ["kept", { "Claims a coal exit": true, "Coal exit year": 2030, [`?${FIRM}`]: true }],
      ["broken", { "Claims a coal exit": true, "Coal exit year": 2030, [`?${FIRM}`]: false }],
      ["broken", { "Claims a coal exit": true, "Coal exit year": 2038 }],
    ],
  },
  {
    name: "Coal share below 5 %, or an approved plan", at: "Coal revenue", formula: "[Coal revenue] / [Revenue] * 100 < 5 or [Plan approved] = yes",
    examples: [
      ["kept", { "Coal revenue": 2_000_000_000, Revenue: 100_000_000_000 }],
      ["broken", { "Coal revenue": 8_000_000_000, Revenue: 100_000_000_000, "Plan approved": false }],
      ["kept", { "Coal revenue": 8_000_000_000, Revenue: 100_000_000_000, "Plan approved": true }],
    ],
  },
  {
    name: "Green capex at most three times the taxonomy figure", at: "Green capex", formula: "[Green capex] <= 3 * [Taxonomy-aligned capex]",
    examples: [
      ["kept", { "Green capex": 2_400_000_000, "Taxonomy-aligned capex": 1_900_000_000 }],
      ["broken", { "Green capex": 4_200_000_000, "Taxonomy-aligned capex": 1_100_000_000 }],
    ],
  },
  {
    name: "Taxonomy turnover fits revenue", at: "Taxonomy turnover", formula: "about([Taxonomy turnover], [Revenue], 2 %)",
    examples: [["kept", { "Taxonomy turnover": 59_600_000_000, Revenue: 59_700_000_000 }], ["broken", { "Taxonomy turnover": 52_000_000_000, Revenue: 59_700_000_000 }]],
  },
  {
    name: "Carbon price in a plausible band", at: "Internal carbon price", formula: "20 <= [Internal carbon price] <= 300",
    examples: [["kept", { "Internal carbon price": 85 }], ["broken", { "Internal carbon price": 4 }]],
  },
  {
    name: "Scope 3 restated together with Scope 1 and 2", at: "Scope 3 restated", formula: "[Scope 3 restated] = yes", onlyIf: "[Scope 1 and 2 restated] = yes",
    examples: [
      ["kept", { "Scope 1 and 2 restated": true, "Scope 3 restated": true }],
      ["broken", { "Scope 1 and 2 restated": true, "Scope 3 restated": false }],
    ],
  },
];
