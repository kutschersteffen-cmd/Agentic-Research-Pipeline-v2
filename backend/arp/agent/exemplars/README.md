# Gold-Standard Exemplars (ARP v2 Few-Shot Library)

Place anonymized house gold-standard examples here (`<format_id>.md` or `<format_id>.de.md` / `<format_id>.en.md`).
`output_formats.load_exemplar(format_id, lang)` automatically loads the matching exemplar (capped at 1,800 chars)
as a style and structure reference in `prompt_rules(...)` so every generated document matches house density and tone.

To replace a default example with your own approved IC memo, voting brief, or client RFP answer, overwrite the
corresponding `.md` file — no code change is needed.
