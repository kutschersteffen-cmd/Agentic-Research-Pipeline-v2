# Outlook meetings against the Engagement Tracker

Status: Approved. The owner asked for this control on 23 Dec 2026 ("baue das ein"). The building thread wrote this table; the owner has not read it.
Slug: `outlook-tracker-control`
Risk: `risk:normal`. No Alembic revision, no new dependency. Sends e-mail, so it is off until connected and switched on.

## Summary

A control over engagement meetings. ARP reads the calendar of one Outlook mailbox and the entries of the Engagement Tracker, which is Aladdin
Research. A past engagement meeting without an entry is `Missing in tracker`: the engagement lead gets a reminder after 7, 14 and 21 days, then
the line manager is told. People can create the entry in Aladdin from ARP. Set-up: `docs/OUTLOOK_ALADDIN.md`.

## Decisions

1. **Five states.** `missing`, `to_check` (company not recognised, or nobody from outside invited: every domain of the watched mailbox and of the team is ours), `upcoming` (next 90 days), `in_tracker`, `dismissed`.
2. **An entry belongs to a meeting** of the same company within 7 days. When only the day it was published is known: up to 30 days after the meeting. One entry stands for one meeting.
3. **Mails** go to the lead after 7, 14 and 21 days and to the line manager, with the lead in copy, after 28 days (setting, 22 to 90). Two mails are at least 7 days apart, so a control that starts late still sends three reminders first. None on weekends. One mail per lead and check, with all their meetings. A new lead starts with the first reminder; the line manager hears only of reminders known to be sent.
4. **No false alarm.** Mails go out only when Outlook and Aladdin were both read in the same check. `to_check` gets none.
5. **Nothing twice.** A mail and an entry are written down before they go out. When the answer is lost, the page says that it is not known if it worked:
   the mail is not sent again, and the entry is created again only after a person says that they looked in Aladdin. Only a clear refusal frees both.
6. **The lead** is the one of the open engagement, else of the engagement list, else the first person of the team invited. A person can pick another.
7. **Data kept:** of an event its title, times, attendees and link; of an entry its id, title, author, day and company codes. Never the text. Private and cancelled events are skipped, and removed when they become so later.
8. **The company of a new entry** is its ISIN (CUSIP in the US and Canada), else the code of earlier entries whose title starts with its name. The form shows it.
9. **On Today** missing and upcoming meetings stand under `Meetings`; the watched mailbox wins over a loaded calendar file, also for a settled meeting.

Supersedes the non-goal "no e-mail and calendar connection" of `engagement-desk`.

Not part of it: writing to the calendar, changing or deleting an entry in Aladdin, reading the text of an entry.

## Acceptance

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| TC-1 | a meeting of 5 days ago with an outside guest whose title names a company with an open engagement; no entry | check, then `GET /tracker` | state `missing`, with the lead and open topics of the engagement | unit |
| TC-2 | a meeting in 5 days | same | state `upcoming` | unit |
| TC-3 | a past meeting whose title and guests name no company | same | state `to_check`, problem `No company recognised` | unit |
| TC-4 | a past meeting with colleagues only | same | state `to_check`, problem `Nobody from outside is invited` | unit |
| TC-5 | two meetings with one company, one entry | same | one is `in_tracker`, one is `missing` | unit |
| TC-6 | a missing meeting, reminders on | checks on days 7, 14, 21 and 28 | reminders 1, 2, 3 to the lead, then one mail to the line manager with the lead in copy; nothing after that | unit |
| TC-7 | the control is switched on 40 days after a meeting | checks on the days after | the first mail is reminder 1; each next one 7 days later | unit |
| TC-8 | reminders off (the default) | check on day 7 | no mail | unit |
| TC-9 | Aladdin does not answer | check on day 7 | no mail; the page shows the error and the time of the last good reading | unit |
| TC-10 | an entry is linked to a missing meeting, reminders on | check on day 8 | no mail; state `in_tracker` | unit |
| TC-11 | a missing meeting with a logged contact | open the draft | its text is the summary of the contact | unit |
| TC-12 | same | create the entry | Aladdin holds one new note with this title and text; the meeting is `in_tracker` | unit |
| TC-13 | the entry was created | create it again | refused with 409; Aladdin still holds one note | unit |
| TC-14 | a missing meeting | `Not an engagement` with a reason | state `dismissed`; no mail on day 7; `Take back` makes it `missing` again | unit |
| TC-15 | a meeting to check | pick the company, then a lead | state `missing` with that company and lead | unit |
| TC-16 | a coming meeting is moved, cancelled or made private in Outlook | check | the new day; the cancelled and the private one are gone | unit |
| TC-17 | an analyst; an approver | change the settings | 403; stored | unit |
| TC-18 | no settings in `.env` | `GET /tracker` | names each missing setting; no check can be started | unit |
| TC-19 | connected | `Check now` twice | one job is queued | unit |
| TC-20 | one missing and one upcoming meeting | `GET /desk/today` | both stand under `meetings`; the missing one leads to `#/stewardiq/tracker` | unit |
| TC-21 | a calendar of several pages | check | every event is read | unit |
| TC-22 | Aladdin cuts an answer | check | every entry is read | unit |
| TC-23 | either Aladdin API | read and create | path, headers, sign-in and body follow BlackRock's published description | unit |
| TC-24 | a refused call | read the error | it names no secret, no address and no text of the answer | unit |
| TC-25 | meetings in all five states | open `#/stewardiq/tracker` | five counts; missing, to check and upcoming are listed; a count filters; the mails sent and the next one are named | unit |
| TC-26 | a missing meeting | `Create entry`, `Link entry` | the form starts with the logged contact; an id unknown to Aladdin shows `Aladdin has no entry with this id.` | unit |
| TC-27 | same | leave out, pick a company, pick a lead | reason, company and lead are sent | unit |
| TC-28 | not connected; a viewer | open the page | the missing settings are named; a viewer sees no buttons | unit |
| TC-29 | the settings page | approver saves; analyst opens | switch, days and people are stored; the analyst cannot change them | unit |
| TC-30 | Aladdin creates the entry but its answer is lost | `Create entry` again | 409 until `I looked in Aladdin` is ticked; Aladdin holds one note; the next check links it | unit |
| TC-31 | Outlook sends a mail but its answer is lost | three checks | one mail; the page says that it is not known if it was sent | unit |
| TC-32 | three reminders to one lead, then another lead | checks on the days after | three reminders to the new lead, then a mail to their line manager that counts only reminders known to be sent | unit |
| TC-33 | two missing meetings of one lead, reminders switched on | check | one mail that names both | unit |
| TC-34 | a company without ISIN; a note `Peer review against <company>` with another company's code | open the draft, create | no code, 422; the code of a note whose title starts with the company is taken | unit |
| TC-35 | a past missing meeting is made private or cancelled | check | it is gone; no mail | unit |
| TC-36 | a colleague with another domain that is in the team list | check | the meeting is `to_check`; no mail | unit |
| TC-37 | a dismissed meeting that is also in a loaded calendar file | `GET /desk/today` | it is not listed | unit |
| TC-38 | an entry in Aladdin, or a calendar entry, whose day is not an ISO date, or without an id | check | nothing of it is stored, the page answers 200, its connection says what is wrong; no mail | unit |
| TC-39 | a meeting a person gave to company Y | Y is merged into X in the Data Hub | the meeting belongs to X | unit |
