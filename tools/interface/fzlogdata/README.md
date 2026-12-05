# fzlogdata - Log data gathering, inspection, analysis tool

This tool is used to parse the Log to gather information within
it, to inspect its integrity, and to analyze data.

Modes:

- `-I`: collect possible integrity issues in the Log (the "Full Issues
  Inspection" button under Log Condition on the Admin page).
- `-T`: Log timeline. Loads all Log chunks (without entries) and tallies, for
  each local calendar day, the logged time that falls in it and the number of
  chunks that began on it. With `-F html` (the default) this renders
  `templates/Log_timeline_template.html`, a page with a monthly share-of-days
  chart, a one-row-per-year day grid, a table per year and a list of gaps
  without Log. With `-F json` it writes the data itself:
  `{"generated", "oldest", "newest", "num_chunks", "unclosed", "inverted",
  "days": [["YYYYmmdd", minutes, chunks], ...]}` (days without Log are left
  out). The "Log Timeline" button under Log Condition on the Admin page opens
  it via `fzlogdata-cgi.py?timeline=true`.

  The page also has a chart of hours logged per day with Log, by month (near
  24 h means whole days are logged, lower means part-day logging), and
  interpretive notes on periods. Notes are shown as numbered bands on the
  monthly charts and in the tooltips, and are added, edited and deleted on the
  page (shift-click a day or month to pick the period). They are stored in
  `/var/www/webdata/formalizer/log_timeline_notes.json` through
  `fzlogdata-cgi.py`: `?timeline_notes=get` returns them, and POST with
  `timeline_notes=save` (`id` to edit, `from`, `to`, `text`; dates as
  YYYYmmdd) or `timeline_notes=delete` (`id`) changes them.
- `-C`: time data for a list of Log chunks.

This is used by:

- fzlogdata-cgi.py
- selectchunks.py

---

Randal A. Koene, 20240418
