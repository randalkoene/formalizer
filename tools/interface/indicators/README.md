# indicators — reminders that flash on Formalizer pages

`indicators.py` keeps a small JSON file of reminder states,
`/var/www/html/formalizer/indicators.json`. Formalizer pages read that file
and make a button flash red while its reminder is due. Something you do, such
as closing a Log chunk on a particular Node, clears the reminder; a periodic
test sets it again when it is due.

## The indicators

| Indicator | Cleared by | Set by `-T` when | Flashing button on |
| --- | --- | --- | --- |
| `WeekGoals_Overdue` | `indicators.py -W`, run when a Log chunk of Node 20240603105017.1 (Set and check weekly goals) closes | more than 7 days since it was cleared | Log page, Schedule board, DayWiz (Milestones line), dashboard* |
| `DayWiz_Overdue` | `indicators.py -D`, run when a Log chunk of Node 20091115180507.1 (Scheduling System Protocol, DayWiz) closes | more than 1 day since it was cleared | Log page, Schedule board, dashboard* |
| `Email_Overdue` | `indicators.py -E` (also as part of `-T`) | more than 20 unread emails, as counted in `/tmp/email-count.log` | Log page (Inbox Triage button), dashboard* |

\* The dashboard (`fzdashboard`) flashes any of its buttons that has `"id"` set
to an indicator name in the dashboard's JSON configuration.

`Day_BTF_WORK` is not a reminder. It holds today's WORK hours, which `fzlog`
writes when it closes a chunk (if `work_BTF_on_closechunk` is set in the `fzlog`
configuration). The Log page shows it on the Today Review button.

## How the pieces connect

1. **Clearing, through `@ONCLOSE`.** A Node description can contain
   `@ONCLOSE:<program>,<arg>=<value>,...@` (or `@ONOPEN:...@`). When `fzlog`
   closes a Log chunk on that Node, it runs `/usr/lib/cgi-bin/<program>` with
   those arguments. `<arg>=` with an empty value passes just the flag, so
   `@ONCLOSE:indicators.py,-W=@` runs `/usr/lib/cgi-bin/indicators.py -W`. Only
   programs listed in the `fzlog` configuration (`"onopen_onclose":
   "indicators.py&fzinfo"`) can run this way. Output, if any, goes to
   `/var/www/webdata/formalizer/fzlog-onopen-onclose.log`.
2. **Clearing** (`-W`, `-D`, `-E`) sets the indicator's `state` to false and its
   `t_update` to now.
3. **Testing.** `indicators -T` runs every hour from `tools/glue/fzhourly_do.source`
   (after `email-info` writes `/tmp/email-count.log`). It sets each `state` from
   the time since `t_update` (or from the email count).
4. **Showing.** The pages fetch `/formalizer/indicators.json` (every 10 seconds on
   the Log page, every minute on DayWiz) and add or remove the CSS class
   `flashing` on the button with the indicator's id (`WeekGoals`, `DayWiz`,
   `Email_Overdue`).

So the Week Goals button starts flashing up to an hour after the 7 days are up
(at the next hourly test) and stops within seconds of closing a Log chunk on
Node 20240603105017.1 (as soon as a page reads the file again).

## Weekly update

The weekly update in Node 20240603105017.1 now includes `milestones -u` (see
`tools/system/milestones/README.md`) and a Week Goals session with Claude
("update my week goals"). The `WeekGoals` reminder covers both, since both are
done in that Node's Log chunk.

## Usage

```
indicators.py -T    # test all indicators and update the file (hourly cron)
indicators.py -W    # Week Goals updated (Node 20240603105017.1 closed)
indicators.py -D    # DayWiz done (Node 20091115180507.1 closed)
indicators.py -E    # email dealt with
```

The file is created world-writable (0666) if it does not exist, so that both
cron and the web server (CGI) can write it.

## Adding an indicator

1. Add it to `data` in `indicators.py`, with `state` and `t_update`, plus a
   clearing option and a `*_check()` function called from `Indicators_Tests()`.
2. Add `@ONCLOSE:indicators.py,-X=@` to the Node whose Log chunk should clear it,
   or call it from wherever the action happens.
3. Give a button the indicator's id on the pages that should flash, and check
   that page's script reads the new key from `indicators.json`.

Randal A. Koene, 2026-01-05
