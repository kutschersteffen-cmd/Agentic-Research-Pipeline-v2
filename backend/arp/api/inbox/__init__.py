"""The Inbox (spec home-inbox-tasks): one list of tasks over every workspace, decided part by part.

`model` holds what the routes answer and the rule who sees an open part, `review`, `steward` and `others` are the sources, `records` what
the Inbox itself stores (sent back parts, dismissed runs, its own decisions), `service` puts the sources together. It lives in the API layer
because it needs several domains; every decision goes through the function that decided it before."""
