// The rules in words, for the tab `Rules` (spec voice-influence, decisions 4, 6, 8 and 10 to 13), with the wording of the FIR method.
// The rule itself is backend/arp/domains/stewardiq/voice/rule.py; a change there changes these texts.

export type TestText = { id: string; name: string; yes: string; field: string; no: string; noData: string; fir: string };
export type LevelText = { title: string; needs: string; tests: TestText[] };

export const LEVELS: LevelText[] = [
  { title: "Level 1, No influence", needs: "All 3 tests yes", tests: [
    { id: "1.1", name: "Request on record", yes: "The record is an engagement, and goal and reason each hold text", field: "Goal, reason, interaction class", no: "The record is a dialogue", noData: "Goal or reason is empty", fir: "“A formal request for change […] this request is substantiated”" },
    { id: "1.2", name: "First contact", yes: "1 counted contact is linked to the goal", field: "Contact: goal, date, kind", no: "Never", noData: "No counted contact is linked", fir: "“An initiation activity”" },
    { id: "1.3", name: "Answer asked for", yes: "1 counted contact is a meeting, call or AGM question, or a letter or e-mail in which we asked for an answer", field: "Contact: kind, We asked for an answer", no: "Only letters and e-mails, and none asked for an answer", noData: "Only letters and e-mails, and one has no entry", fir: "“An explicit expectation of interaction”" },
  ] },
  { title: "Level 2, Not demonstrable", needs: "Level 1 and test 2.1 yes", tests: [
    { id: "2.1", name: "Later contact", yes: "1 more counted contact, at least 1 day after the first", field: "Contact: date", no: "No contact on a later day", noData: "Test 1.2 has no data", fir: "“One or several follow-up activities”" },
  ] },
  { title: "Level 3, Probable", needs: "Level 2 and all 4 tests yes", tests: [
    { id: "3.1", name: "Goal reached or partly reached", yes: "At least 1 sub-target is proven, or 1 linked promise is kept", field: "Proof of the change, promise status", no: "Goal is open with nothing proven, or closed as not reached", noData: "Goal is closed, and no proof is on record", fir: "“An outcome that is at least partially aligned with the objective”" },
    { id: "3.2", name: "Proof of the change", yes: "1 company or register document shows the change. Its date is the change date", field: "Proof of the change: document, date", no: "Test 3.1 is no", noData: "No document is on record", fir: "“Evidence of the company’s progress”" },
    { id: "3.3", name: "Not too early", yes: "The change date is at least 30 days after the first contact", field: "Change date, contact date", no: "Fewer than 30 days, or before the first contact", noData: "One of the dates is missing", fir: "“Neither too close to the engagement”" },
    { id: "3.4", name: "Not too late", yes: "The change date is at most 730 days (24 months) after the last contact before it", field: "Change date, contact date", no: "More than 730 days, or no contact before it", noData: "One of the dates is missing", fir: "“Nor too far removed in time”" },
  ] },
  { title: "Levels 4A, 4B and 5", needs: "Level 3 and test 4.1 yes, plus the tests of that level", tests: [
    { id: "4.1", name: "Our added value", yes: "The role is not passive support, and 1 of these is on record with a source: benchmark, expert, method, argument paper, proposed milestones", field: "Role, our added value", no: "The role is passive support", noData: "Nothing is on record", fir: "“Value added by the investor”. “A passive supporter or signatory cannot claim […] a high likelihood of influence”" },
  ] },
  { title: "Level 4A, Very likely, clues", needs: "Tests 4A.1 and 4A.2 yes", tests: [
    { id: "4A.1", name: "Enough clues", yes: "At least 3 of the 5 clues below are yes", field: "See the clues", no: "Fewer clues, also with those that have no data", noData: "Clues without data could still reach 3", fir: "“A set of clues which, through their convergence and timing, demonstrate influence”" },
    { id: "4A.2", name: "A clue from the company", yes: "Clue 4 or clue 5 is yes", field: "See the clues", no: "Neither is yes", noData: "Test 1.2 has no data", fir: "“The clues can relate to activities, outcomes and (particularly) outputs”" },
  ] },
  { title: "Level 4B, Very likely, loop", needs: "Tests 4B.1 to 4B.3 yes", tests: [
    { id: "4B.1", name: "Obstacle on record", yes: "The obstacle is named, with a dated company document or minutes", field: "Obstacle", no: "No obstacle is on record", noData: "Never", fir: "“Description of the obstacle / barrier / initial blockage”" },
    { id: "4B.2", name: "Worked on together", yes: "Counted contacts on at least 2 different days before the change are about the obstacle", field: "Contact: About the obstacle", no: "Fewer than 2 days", noData: "Never", fir: "“Joint reflection / Negotiation / Joint brainstorming”" },
    { id: "4B.3", name: "Obstacle removed", yes: "A document shows that the obstacle is removed. It is dated on or before the change date", field: "Removal of the obstacle", no: "Dated before the obstacle, or after the change", noData: "No document is on record", fir: "“The obstacle preventing the company’s development has been removed”" },
  ] },
  { title: "Level 5, Recognised", needs: "Tests 5.1 to 5.3 yes", tests: [
    { id: "5.1", name: "Company document", yes: "1 document of the company, dated on or after the first contact", field: "Acknowledgment: document, date", no: "No document is on record, or it is dated earlier", noData: "Test 1.2 has no data", fir: "“Private document (email) or public document […] issued by the company”" },
    { id: "5.2", name: "Names us", yes: "The quote contains one of our names, or that of a coalition we belong to", field: "Acknowledgment: quote. Settings: our names in company documents", no: "No name is in the quote", noData: "No name of ours is set", fir: "“Recognising the added value of engagement by the investor or coalition”" },
    { id: "5.3", name: "Names the goal", yes: "The quote contains a key term of the goal", field: "Acknowledgment: quote. Request: key terms", no: "No key term is in the quote", noData: "No request with key terms is on record", fir: "“What would not have happened without the engagement, as acknowledged”" },
  ] },
];

export const CLUES: [name: string, yes: string, field: string][] = [
  ["1 Repeated contact", "Counted contacts on at least 3 different days before the change", "Contact: date"],
  ["2 Top-level contact", "1 counted contact at one of these levels: Board / Chair, Lead Independent Director, C-Suite / Executive", "Contact: level of the contact person"],
  ["3 Escalation", "1 of these between first contact and change: letter to the board or chair, vote against management, filed resolution, public statement", "Escalation stage"],
  ["4 Company came to us", "1 counted contact after the first was started by the company", "Contact: started by"],
  ["5 Promise before the change", "1 linked promise, made at least 1 day after the first contact and before the change", "Promise date"],
];

export const ROLES: [name: string, yes: string][] = [
  ["Bilateral", "The collaboration mode is Individual"],
  ["Lead", "A joint engagement, we are lead or co-lead, and a coalition document names us as such"],
  ["Active support", "Not lead, and at least 1 linked contact names our people"],
  ["Passive support", "A joint engagement, and no linked contact names our people"],
];

export const CASES: [name: string, result: string][] = [
  ["Joint engagement", "For lead and active support only contacts with our people count. For passive support the contacts of the coalition count, and level 3 is the highest."],
  ["Goal only partly reached", "Counts for level 3 as soon as 1 sub-target is proven by a document."],
  ["Change published before our first contact", "Test 3.3 is no. Level 2 is the highest."],
  ["Goal closed without a result", "Test 3.1 has no data. Level 1 or 2 stays and the gap is shown."],
  ["Goal still open", "The level is shown, but goes into a report only once the goal is closed."],
  ["Wrong record", "It is excluded with a reason, and the level is worked out again."],
];
