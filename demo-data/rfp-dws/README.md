# RFP Answers demo: DWS Stewardship Statement

Showcase data for the RFP Answers page (5-minute scene). Source: the public *DWS Stewardship Statement 2026*
(`DWS Stewardship Statement 2026_update.pdf`, Google Drive "Meine Ablage/ARP Test"). The PDF is not committed.

| File | What it is | Where it goes in the app |
|---|---|---|
| `dws_approved_answers_library.xlsx` | 25 approved question-and-answer pairs, one per section of the statement, each with a `Source` column (section and page) | RFP Answers → Library → Import (`POST /api/rfp/library/import`, or `arp rfp library import <file>`) |
| `DWS Stewardship Statement 2026_update.pdf` (from Drive) | The statement itself, as reference document | RFP Answers → Documents → Upload |
| `rfp_questionnaire_stewardship.xlsx` | New investor questionnaire, 14 questions, empty `Response` column | RFP Answers → New project → upload, then Auto-fill and Export |
| `rfp_questionnaire_stewardship.docx` | Same questionnaire as Word table with `[Response]` placeholders | Alternative to the .xlsx |
| `ANSWER_KEY.md` | Presenter only: what the app should do with each question | Do not upload |

The questionnaire mixes reworded library questions (reuse or adapt an approved answer), two questions only the
statement PDF answers (board mandates p. 21, auditor rotation p. 8), one partly new question (Climate Action 100+)
and one question with no source (2025 engagement figures), which should stay "no source" rather than be invented.

The library answers quote or closely follow the statement; they were written by Claude and are demo data,
not answers DWS has approved. The investor in the questionnaire is fictitious.
