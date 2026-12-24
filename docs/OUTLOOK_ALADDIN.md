# Connect Outlook and Aladdin

StewardIQ watches the calendar of one Outlook mailbox and checks each past engagement meeting against the Engagement Tracker, which is
Aladdin Research. A meeting without an entry gets reminders after 7, 14 and 21 days; then the line manager is told. The page is
`#/stewardiq/tracker`, the reminders are switched on under `#/stewardiq/settings/reminders` and are off until then.

The settings below go into `backend/.env`. Restart the API and the worker afterwards. The worker checks every hour; `Check now` on the page checks at once.

**Not yet tried against the real systems.** ARP was built from the public descriptions of BlackRock and Microsoft and tested against
stand-ins. Keep the reminders off until the page shows the right meetings and entries for a week. Compare the number of entries with Aladdin too:
its answers do not say when they were cut, so entries could be missing here.

## Outlook

Your Microsoft 365 administrator registers an app in Entra ID and gives it a client secret. ARP signs in as this app, without a user.

| Setting | Value |
|---|---|
| `ARP_OUTLOOK_TENANT_ID` | Directory (tenant) id |
| `ARP_OUTLOOK_CLIENT_ID` | Application (client) id |
| `ARP_OUTLOOK_CLIENT_SECRET` | The client secret. It expires; note the day. |
| `ARP_OUTLOOK_MAILBOX` | The mailbox whose calendar holds the engagement meetings |
| `ARP_OUTLOOK_SENDER` | The mailbox that sends the reminders. Unset: the watched one. |

The app needs two rights, each for these mailboxes only: read the calendar and send mail. Give them in Exchange Online with
[RBAC for Applications](https://learn.microsoft.com/exchange/permissions-exo/application-rbac):

```powershell
New-ServicePrincipal -AppId <client id> -ObjectId <object id of the enterprise app> -DisplayName "ARP"
New-ManagementScope -Name "ARP mailboxes" -RecipientRestrictionFilter "PrimarySmtpAddress -eq 'stewardship@example.com'"
New-ManagementRoleAssignment -App <object id> -Role "Application Calendars.Read" -CustomResourceScope "ARP mailboxes"
New-ManagementRoleAssignment -App <object id> -Role "Application Mail.Send" -CustomResourceScope "ARP mailboxes"
Test-ServicePrincipalAuthorization -Identity <object id> -Resource stewardship@example.com
```

Do not also grant `Calendars.Read` or `Mail.Send` in Entra ID: that would open every mailbox to the app. A change can take up to two hours.

ARP reads the subject, the times, the attendees and the link of an event, never its text. It skips events marked private, personal or confidential.

## Aladdin

Your Aladdin contact issues an API key and a sign-in for the Investment Research APIs. Both APIs below are marked alpha by BlackRock.

| Setting | Value |
|---|---|
| `ARP_ALADDIN_URL` | `https://<client>.blackrock.com` |
| `ARP_ALADDIN_API` | `research_notes` (default, Research Note API v2) or `engagements` (Engagement API v1) |
| `ARP_ALADDIN_API_KEY` | API key |
| `ARP_ALADDIN_CLIENT_ID`, `ARP_ALADDIN_CLIENT_SECRET` | OAuth client credentials with the read and write scopes of that API |
| `ARP_ALADDIN_TOKEN_URL` | Unset: `<url>/api/oauth2/default/v1/token` |
| `ARP_ALADDIN_USERNAME`, `ARP_ALADDIN_PASSWORD` | Instead of OAuth |
| `ARP_ALADDIN_FILTER` | Which notes are engagements, in Aladdin's filter language, as a JSON list. Unset: every note counts. |
| `ARP_ALADDIN_DATE_FIELD` | The custom field with the day of the meeting. Unset: the day the note was published, up to 30 days after the meeting. |
| `ARP_ALADDIN_TEMPLATE_ID`, `ARP_ALADDIN_TEMPLATE_VERSION` | The template of a new entry (id for research notes, name for engagements) |
| `ARP_ALADDIN_CATEGORY`, `ARP_ALADDIN_PERMISSION_GROUPS` | Category of a new entry and who may read it (JSON list) |

Ask your Aladdin contact for: the API in use, the filter for engagement notes, the name of the field with the meeting day, the template and
the permission groups. ARP keeps the id, title, author, day and company codes of an entry, not its text.

`ARP_APP_URL` is the address of ARP; the reminders link to it.

## When something does not match

- **A meeting stands under `To check`:** no company was recognised, or nobody from outside is invited. Say which company it was, or that it was not an engagement.
  From outside is everybody whose e-mail domain is neither the one of the watched mailbox nor one of the people under `Settings`, `Reminders`.
- **An entry is not found:** it is more than 7 days from the meeting, or its company was not recognised. Use `Link entry`.
- **`Not known if the entry was created`:** Aladdin did not answer. ARP creates no second entry until somebody says that they looked there.
- **A new entry is refused:** ARP names the company by its ISIN (CUSIP in the US and Canada), else by the code of earlier entries whose title starts with
  the company. The form shows the code. When Aladdin does not know it, enter the engagement there and use `Link entry`.
- **Nobody gets a mail:** the lead has no e-mail address in the settings, a connection failed in the last check, or it is a weekend.
