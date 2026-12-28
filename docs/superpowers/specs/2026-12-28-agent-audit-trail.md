# The audit trail of an answer

Slug: `agent-audit-trail` · Status: approved under the owner's standing rule for specs · Date: 2026-12-28

## What and for whom

Everyone who asks ARP a question can open what ARP did for the answer, step by step, and check it by hand without ARP: who or what worked in
each step, with which inputs, on which stored values, how each figure is calculated, and where each number of the text stands. The same trail
comes as a file: Excel with live formulas, Word, PDF, Markdown, text and JSON. The owner asked for it on 2026-12-28: detailed enough "for the
verification of the results (for example recalculating by hand)", in the app and as a file, based on the regulation.

## What happens

1. While ARP answers, each read notes the stored values it calculates from and the figures it returns (`arp.platform.semantic.working`).
   Nothing is noted outside an agent answer.
2. When the turn ends, the trail is built once in the language of the question and stored beside the turn (`app_documents`, namespace
   `agent_audit`). The data behind an answer changes later; the trail does not. When storing fails, the person still gets the answer.
3. Every trail has a number, the checksum of the trail before it and its own SHA-256. The app, the files and `arp agent audit-check` call a
   trail changed when its checksum does not fit, when its own values do not give its figures, or when the trail after it (or the end of
   the chain) names another checksum. The checksum covers the fields a trail was stored with, so a later version of ARP may add fields.
4. **Audit trail** below each finished answer opens the trail in the place of the chat. **Export** has the six files. **Run again on today's
   data** repeats the reads with the rights of the person who clicks and lists the figures that differ; nothing is stored.

An answer from before trails were stored gets a trail built from the answer itself. It says that the values behind the figures are missing.
An answer from later without a stored trail says instead that its trail was deleted or could not be stored.
The voting record that an answer shows from the Proxy Desk is today's data. The app and the files say that it is not part of the trail.
Plans, Research Desk answers, calculations and proposed changes show the steps their own records hold.

## Limits

- The trail shows that a number of the text also stands in the data, and where. It does not prove that the sentence around it is right.
- In an answer about votes that ARP writes itself, each number keeps the figure it was written from, so its place is not searched for.
- In every other text, such as one a language model wrote, a number gets a place only when the text around it names the company, subject,
  reason or measure of that place. One value can stand in several places of the same name; the trail then names the first.
- A number that matches no value is listed as "not matched, please look". Numbers a sentence derives itself (such as "5 rarer reasons are not
  shown") are among them.
- At most 5,000 rows of a table are kept. A longer table says so and its figures are marked as not checked.
- The checksums show a change. They do not stop a person with write access to the database from rebuilding the whole chain,
  and a trail counts as missing only while the end of the chain is still there.
- ARP deletes no trail by itself. How long records are kept, and who may delete them, the operator decides.

## What the rules ask for

This is our reading of the rules, not legal advice. Which of them apply depends on the operator and on what an answer is used for.

| Rule | Asks for | In the trail |
| --- | --- | --- |
| MiFID II, Delegated Regulation 2017/565, Art. 72(1) | Records that let the authority rebuild each stage, that show corrections and the state before, and that cannot be changed otherwise | Every step with inputs and values; write-once, number and checksum; later acceptance listed apart |
| MAR, Delegated Regulation 2016/958, Art. 3 | In a recommendation, facts apart from interpretation and estimates; sources; date and time | Who worked in each step (person, fixed rule, language model, database, code), source and trust level of a value, time of each step |
| AIFMD, Delegated Regulation 231/2013, Art. 64 to 66 | Records of decisions and orders, kept for at least five years | A record for each answer; the period is the operator's to set |
| ESMA statement on AI in investment services (ESMA35-335435667-5924), 23 and 24 | Records of how AI is used: decisions, data sources, the algorithms and their changes | Model, checksum of its instructions, ARP version, the reads it chose and its reason |
| DORA, Delegated Regulation 2024/1774, Art. 12 | Logs protected against tampering, with exact time | Checksums and `arp agent audit-check`; times in UTC from the server's clock |
| EU AI Act, Art. 12 and 19 | For high-risk systems: automatic logs, kept for at least six months | Written automatically for every answer. ARP is not classed as high-risk here; that is the operator's call |

## Non-goals

No approval step, no signature of a certificate authority, no automatic deletion, no trail for screens that do not use the agent.

## Acceptance

Given for AC-1 to AC-9: `ARP_AGENT_KNOWN_QUESTIONS=true`, no model key, and five stored votes of Apple Inc. at one meeting on director elections: four against
management, three of these with a stored reason, two of them naming a lack of independence.

| ID | Given | When | Then (observable, exact) | Checked by |
|------|-------|------|--------------------------|------------|
| AC-1 | the question "Wie haben wir bei Apple zur Unabhängigkeit der Boards abgestimmt?" was answered | `GET /api/agent/turns/{id}/audit` | 200; `unchanged` is true; the steps are "Die Frage", "Abfrage wählen", "Abstimmungen gelesen", "Antwort schreiben", "Zahlen prüfen", done by person, rule, database, rule, rule | holdout |
| AC-2 | as AC-1 | same | the third step has the figures Stimmen 5, Gegen das Management 4, Davon begründet 3, Mangelnde Unabhängigkeit 2, Kein Grund gespeichert 1, each with `agrees` true and its five stored votes as rows | holdout |
| AC-3 | as AC-1 | `GET …/audit/{fmt}` for xlsx, docx, pdf, md, txt, json | 200 and a file named `arp-audit-trail.<fmt>`; `csv` answers 422 | holdout |
| AC-4 | as AC-1 | the Excel file is recalculated | each figure is a formula over the sheet with its values and gives the shown figure | unit |
| AC-5 | as AC-1 | `POST …/audit/repeat` | the read of the votes comes back with `same` true and no changed figures | holdout |
| AC-6 | after the answer a stored reason of the fourth vote names independence | `POST …/audit/repeat` | `same` is false, "Mangelnde Unabhängigkeit" 2 then and 3 now; `GET …/audit` still shows 2 | holdout |
| AC-7 | another person is signed in | any of the three routes | 404 | holdout |
| AC-8 | the answer is still being worked on | `GET …/audit` | 409 | unit |
| AC-9 | three answers | the stored trail of the second is changed in the database | `GET …/audit` of it has `unchanged` false; `arp agent audit-check` prints "3 audit trails checked, 1 faults" and exits 1 | unit |
| AC-10 | a trail is deleted from the database | `arp agent audit-check` | names the trail after the gap and exits 1 | unit |
| AC-11 | a table answer in which two companies have the same value | `GET …/audit` | each number is found at the figure its row and column name, not at the other company's | unit |
| AC-12 | a finished answer on Agent ARP | **Audit trail**, then **Back to the answer** | the trail stands in the place of the chat, then the chat is back; at 390 px nothing is wider than the screen | evaluator |
| AC-13 | a stored figure that its values do not give | the trail is opened | "1 figure does not agree with the values below. Check before you use the answer." | unit |
| AC-14 | storing the trail fails | a question is asked | the answer comes back as before | unit |
| AC-16 | an answer names 24 votes at a company, and only another company has the value 24 | `GET …/audit` | the number is "not matched", never at the other company | unit |
| AC-17 | the question "Wie haben wir bei Apple abgestimmt?" was answered | `GET …/audit` | the third step has "Apple Inc.: Gegen das Management" 4 with `agrees` true; every number of the text has a place | unit |
| AC-18 | the stored trail is deleted | `GET …/audit` and the file `txt` | `missing` is true; the file says "Der Audit Trail dieser Antwort fehlt."; the app does not say that the answer is from before trails were stored | unit |
| AC-19 | a stored trail is changed and given a fitting new checksum | `GET …/audit` | `unchanged` is false | unit |
| AC-20 | a trail was stored by a version of ARP without one of today's optional fields | `GET …/audit` | `unchanged` is true | unit |
| AC-21 | votes at which many figures are equal; a question on all votes, one year, governance, say on pay, director elections or a named reason, on one or two companies, in German and in English | `GET …/audit` | each number stands at the figure that its sentence, row and column name; a limit quoted from our rules and "4 rarer reasons" are "not matched" | unit |
| AC-22 | the return on equity of a company, worked out by ARP | `GET …/audit` | the third step names the formula and lists every input with its fiscal year, value, source and trust level; each input in the text stands at its row | unit |
| AC-23 | any of the 20 key figures | the trail and its Excel file | the figure is calculated again from the listed inputs and agrees; Excel has a live formula over the same cells; a changed input shows as "does not agree". In a ranking this holds for the first 50 | unit |

Must not change: the answer, its time budget in the known-questions check, and what an API read outside an agent answer returns (AC-15, `unit`: existing tests).
