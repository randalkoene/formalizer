# utdorder — a suggested order for the to-do stack

`utdorder` suggests an order for a to-do stack of Nodes, such as the WORK UTD
Nodes (unspecified target dates, ordered by target date). It changes nothing
itself. It serves the **suggested order** buttons next to the WORK UTD buttons
(Log page "WORK UTD (WMG, suggested)", DayWiz "suggested order", Top page "WORK
UTD (suggested)"). Those open the usual drag-and-drop page
(`fzgraphsearch-cgi.py ... &draggable=on&suggest=on`) with the rows in the
suggested order.

Part of the runway work (Plan B package 7; Node 20261025034249.1 and its Log):
the stack was re-sorted too rarely and only at the top, because dragging is too
much work. With a suggested order, a daily check of the top 15-20 rows and of
large moves is enough.

## The rules

The Nodes are put in this order:

1. **Urgent**: an active fixed or exact superior, up to `superior_depth` (4)
   levels up, is due within `horizon_days` (14). Earliest such superior first.
   Repeating superiors count with their next date, so preparation for a weekly
   call comes up before the call.
2. **Someone may be waiting**: the Node has a team member as a dependency (a
   Node in a Named Node List whose name starts with `team-`, except
   `team-alumni`).
3. **A hint**: valuation above 3.0, or `priority` above 0 on an Edge to a
   superior. Highest first.
4. **Everything else**, in the current order.

On top of that, a Node always comes after the Nodes in the list that it depends
on, also through dependencies outside the list. (A dependency cycle is broken
at its best-ranked Node, and noted.)

The rules can change as they are used. Planned: importance hints proposed by
Claude in the weekly update (see the AI-assisted importance hints Node).

## The page

With `suggest=on`, `fzgraphsearch-cgi.py` runs `utdorder -j -L fzgraphsearch_cgi`
after the search. The page then:

- shows the rows in the suggested order;
- gives them the existing target dates, sorted, in that order (the set of target
  dates stays the same; only which Node gets which one changes);
- shows changed target dates in red and marks those rows as modified;
- adds under each description its old position and the reason ("was #12 — for
  exact ... due ...", "team member as dependency: ...", "after its dependencies
  ...").

Drag to adjust, then **Apply TD Updates** as usual. Without `suggest=on` the page
is unchanged.

## Usage

```
utdorder -L <NNL-name>        # text: new position, old position, Node, reason
utdorder -L <NNL-name> -j     # JSON for the page
```

## Configuration

`~/.formalizer/config/utdorder/config.json` (all optional; these are the defaults):

```json
{
"horizon_days" : 14,
"superior_depth" : 4,
"team_nnl_prefix" : "team-",
"team_nnl_exclude" : "team-alumni"
}
```

Randal A. Koene, 2026
