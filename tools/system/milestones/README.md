# milestones — Milestone target dates that follow their dependencies

`milestones` gives each Milestone with a variable or unspecified target date the
date by which its open work is scheduled. Fixed and exact Milestones keep their
dates, and the report lists those whose open work is scheduled later. The aim
(Node 20230907085909.1, Plan B package 7) is a Milestones review that checks how
dates have changed, rather than one where the dates are changed by hand.

It is a separate step from `fzupdate -u`, so that it can be put into processes
and chains as needed. Run it after `fzupdate -u`, so that the dependencies
already have their new Schedule dates.

## The rule

A **Milestone** is an active Node with the Milestone topic (`roadmap` by default,
the topic nodeboard uses for "Milestones Only").

The **open work** of a Milestone is:

- each direct dependency that is active (0 ≤ completion < 1), does not repeat,
  has required time above zero, and does not inherit its target date;
- each sub-Milestone (a dependency that is a Milestone), with the date this
  program gives it. A fixed or exact sub-Milestone counts with its own date. A
  variable or unspecified sub-Milestone without open work does not count.

Left out on purpose:

- **Repeating Nodes** (e.g. a weekly call) never finish, so they cannot set a
  date.
- **Nodes without required time** are links rather than work, e.g. the team
  member and work group Nodes that sit under many Milestones.
- **Inheriting Nodes** take their date from their superiors, so they cannot also
  set the superior's date.
- **Dependencies of ordinary dependencies** are not followed. The rule goes
  down only through sub-Milestones. Following every subtree would pull in, for
  example, the handoff tasks under a team member Node.

The **new target date** of a variable or unspecified, non-repeating Milestone is
the latest target date in its open work, plus `offset_minutes`. A Milestone
without open work keeps its date. Changes smaller than `min_change_minutes` are
not written. The target date property is not changed.

**Later and earlier.** A Milestone always moves later when its work requires it.
It moves **earlier only by at least `earlier_min_days`** (default 7). Smaller
earlier moves are left out, which avoids week-to-week jitter from the daily
`fzupdate -u`; the report lists them. An earlier move can also mean that some of
the Milestone's work has no Nodes yet, so the report lists earlier moves in their
own section, to be checked. This is decided while computing, so a parent
Milestone uses the date its sub-Milestone really gets.

This is the Graph-wide, automatic form of nodeboard's "superior must change"
TD solution (`propose_superior_td_change()` in
`tools/interface/nodeboard/nbgrid.cpp`), limited to Milestones. Like nodeboard,
it uses `Node::effective_targetdate()` for dependencies.

### One run is enough

A Milestone's date depends only on what sits below it: its own dependencies
and its sub-Milestones. It does not depend on which parent the walk came from.
When a parent needs a sub-Milestone, the sub-Milestone is computed completely
first, and the parent uses that new date, not the one stored in the Graph. Each
Milestone is computed once and the result is reused (a `done` flag in a map), so
changes travel up a whole chain of Milestones in a single run.

### Loops

The Milestones on the current path down are kept in a set. A sub-Milestone
already on that path is skipped as a "dependency cycle", so a loop cannot make
the walk run forever. With a loop, which Milestone gets skipped depends on where
the walk starts. Loops themselves are found by the Integrity check on the FZ
Admin page.

## Where it fits in the System

`milestones -u` is part of the **weekly update** in Node 20240603105017.1 (Set
and check weekly goals, Sunday evening), together with rebuilding the Week Goals
in a session with Claude ("update my week goals", skill `week-goals`):

1. `fzupdate -u` has run that day (DayWiz), so dependencies have current dates.
2. `milestones -u`, then read the report.
3. The Week Goals session uses the report: fixed Milestones at risk, and
   Milestones that moved a lot.

Closing the Log chunk of that Node clears the Week Goals reminder (see
`tools/interface/indicators/README.md`), so the Week Goals button on the Log page
and in DayWiz flashes when the weekly update is due again. It runs weekly rather
than daily on purpose: `fzupdate -u` runs every day and places variable and
unspecified Milestones as ordinary Schedule items in between, and the review is
about how Milestone dates changed from week to week. See also
`tools/system/top/system.html` (Progress Feedback).

## Usage

```
milestones -d               # dry run: print the report, change nothing
milestones -u               # set the dates and write the report file
milestones -n <node-id>     # show how one Milestone's date is found (changes nothing)
```

Typical chain: `fzupdate -u` then `milestones -u`.

**From the browser:** the Milestones page, `/cgi-bin/milestones-cgi.py`
(`milestones-cgi.py`), shows the latest report and has buttons for a dry run,
an update (with a confirmation), and explaining one Milestone. It is linked from
the Milestones line in DayWiz, the Top page ("Milestone Dates", next to Week
Goals) and `system.html`. Both the web server and you write the same report
file, so it lives in `/var/www/webdata/formalizer` (group www-data, writable for
both; `/var/www/html/formalizer` is not writable for the web server), and the
program sets the file to mode 0666. The page shows warnings, e.g. when the
report cannot be written.

**For Claude:** `fzclaude milestones [--week-goals]` shows the latest report,
limited to Milestones in Claude's scope (see `tools/system/fzclaude/README.md`).

## Report

Each run prints, and with `-u` also writes to `report_file`:

- **Moved later**: Milestones whose date moved out, old → new, largest change
  first, with the dependency that set the date.
- **Moved earlier**: the same for Milestones pulled in by at least
  `earlier_min_days`. Check that all of their work has Nodes.
- **Could move earlier by less than `earlier_min_days`**: left as they are.
- **Fixed or exact Milestones with open work scheduled later**: these are at
  risk. Either the work or the Milestone date has to move.
- **Milestones without open work**: candidates to close, or to give work.

Showing the report in DayWiz (the Milestones review) is a follow-up.

## Configuration

`~/.formalizer/config/milestones/config.json`:

```json
{
"milestone_topic" : "roadmap",
"offset_minutes" : 0,
"min_change_minutes" : 1,
"earlier_min_days" : 7,
"report_file" : "/var/www/webdata/formalizer/milestones-report.txt"
}
```

All are optional; the values above are the defaults. An empty `report_file`
writes no report.

## Notes

- Changes are sent to `fzserverpq` as one batch of target dates, the same kind
  of request that `fzupdate` uses.
- When `fzupdate -u` runs again, it places variable and unspecified Milestones as
  ordinary Schedule items again, until `milestones -u` runs after it.

Randal A. Koene, 2026
