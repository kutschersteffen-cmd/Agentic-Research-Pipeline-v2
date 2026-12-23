# Today in six categories

Status: Approved. The owner released the six categories on 23 Dec 2026 ("super.setze das so um"). The building thread wrote this table; the owner has not read it.
Slug: `today-categories`
Risk: `risk:normal`. No Alembic revision, no new dependency, no change to stored rows.

## Summary

`#/stewardiq` shows what waits for the team in six categories instead of one list: Missed timelines, Approaching timelines, No reply, Stalled, Upcoming AGMs, Meetings.
A row of counts on top filters the page. A short part `Approvals` stands below. Each item appears once, in the first category it fits.

## Decisions

1. **Late starts the day after.** What is due today is approaching. Next steps, open promises and goals with a date count; a goal at the step `Delivered` does not.
2. **Approaching looks 30 days ahead**, with 60 and 90 to pick. The server always sends 90 days.
3. **Stalled** is an open engagement without movement for at least the setting `Stalled after, days` (180; 30 to 730) and without a next step or a planned meeting; the date of its goal does not count as one.
4. **Upcoming AGMs** are shareholder meetings of companies with an open engagement in the next 90 days, with the vote recommended so far. If the escalation step `Recommend a vote against` is planned and no vote against is recommended, the line says so.
5. **Meetings** come from a calendar file (`.ics`) a person loads for themselves: coming ones for 30 days, past ones of the last 60 days without a logged contact on that day or the day before or after. Private and confidential events are skipped. An event belongs to a company if title or attendees name it. Only matching events are kept.
   `Approvals` holds what waits for a check or a reader: joint engagements, letters, drafts of reports with open points. A report past its day is a missed timeline.
6. **Amber** is only for missed timelines.
7. `GET /today` no longer sends `planned` and `promises`. Each line has a `category`.

Superseded in `engagement-desk`: the non-goal on calendars (for files), the heading `Needs you` in AC-74 (the lines now stand under `Missed timelines`), and `promises` in AC-155 (the field is gone; the lines still must not be in `waiting`).

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| TC-1 | lines in several categories | open `#/stewardiq`, pick a count | six counts in the order above; only the picked category stays; picking again shows all | unit |
| TC-2 | a next step due today | `GET /today` | its category is `approaching`, `days` is 0 | unit |
| TC-3 | a promise due in 45 days | open the page, pick `60 days` | not shown at 30 days, shown at 60 | unit |
| TC-4 | an open goal due yesterday | `GET /today` | a line of category `missed`, kind `goal` | unit |
| TC-5 | an open engagement without next step whose last movement is 180 days old, setting 180 | `GET /today` | one line of category `stalled` | unit |
| TC-6 | the same with a next step in 20 days | `GET /today` | no `stalled` line | unit |
| TC-7 | a shareholder meeting in 20 days of a company with one open engagement | `GET /today`; close the engagement; again | one line `Shareholder meeting, 1 open engagement`; then none | unit |
| TC-8 | 14 votes for recommended, `Recommend a vote against` planned | `GET /today` | the note ends with `A vote against was planned here` | unit |
| TC-9 | a calendar file with one meeting in 5 days that names a company on the list and one private event | load it | one line of category `meetings`, action `Prepare`; the private event is not stored | unit |
| TC-10 | a past meeting without a contact | press `Log contact` | the form opens with the company and the day of the meeting | unit |
| TC-11 | a contact logged the day after a past meeting | `GET /today` | no line for that meeting | unit |
| TC-12 | a past meeting | press `Not needed`, load the file again | the line is gone and stays gone | unit |
| TC-13 | an event title with a word that only contains a company's short name | load it | it is not matched | unit |
| TC-14 | `Mine`; my calendar has a meeting with a company whose engagement a colleague leads | `GET /today?scope=mine` | action `Prepare` with that engagement, not `New engagement` | unit |
| TC-15 | an event with `CLASS:PRIVATE` that names a company | load the file | it is not kept | unit |
| TC-16 | a colleague dismissed the meeting | load a file with the same event | it is not kept | unit |
| TC-17 | an engagement stalled for 400 days with a goal due in 45 days | `GET /today` | one `approaching` and one `stalled` line | unit |
| TC-18 | a goal at step `Delivered`, its date passed | `GET /today` | no line | unit |
| TC-19 | `Mine`; a colleague and I each lead an engagement with the company of a meeting | `GET /today?scope=mine` | the meeting leads to mine | unit |
| TC-20 | a meeting today, a contact logged yesterday | `GET /today` | the meeting is still listed; with a contact of today it is not | unit |
| TC-21 | two drafts of reports with open points, one due two days ago, one due today | `GET /today` | the first is `missed` with `days` 2, the other `approvals` | unit |
| TC-22 | a report, a letter to one company, letters to many | press their button | the report, the letter of the engagement, the letters to many | unit |
