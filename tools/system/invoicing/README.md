# invoicing

Invoices for work logged in the Formalizer, with a ledger of the intervals
already invoiced. It started with the invoices to the Carboncopies Foundation
(CCF) for Brain Emulation Challenge work (client `ccf-bec`). Other clients can
be added with `invoicing.py client`, but so far only `ccf-bec` is used.

One **accounting session** = one Log interval = one invoice. Sessions follow
each other: a new one starts where the last one ended. A session can end
earlier than planned, to keep the invoice within a budget. The time after
that end then goes into the next session.

## Starting the next invoice

- **Randal:** tell Claude "Let's do the next invoice for the Brain Emulation
  Challenge" (or work on the invoicing Node), and point it to this README.
  Your part is step 4 (the review page), step 9 (sending it), and
  applying the Log note.
- **Claude:** read this README, then the client's `billable.md`, then run
  `invoicing.py status`. It shows the ledger, the accounting document, the
  rules file, from when the time is not yet invoiced, and invoices not yet
  marked paid. Then follow the steps below from step 2. Ask Randal for a
  budget limit before choosing the end.

## Where things are

- `review.py` and `review.html`, in this folder: the review page (step 4),
  which you run yourself.
- `invoicing.py`, in this folder: the tool. Run it as
  `~/src/formalizer/tools/system/invoicing/invoicing.py <command>`.
  - It is not linked into `~/.formalizer/bin` on purpose. The fzclaude guard
    treats every program there as a Formalizer data tool and would make Claude
    ask before each run.
  - `--help` on any command lists its options.
- `~/.formalizer/invoicing/` (or `$INVOICING_DIR`): all data, never in the
  repository.
  - `config.json`: clients (name, rate, currency, BTF category, what counts as
    billable, accounting document, who receives the invoice, invoice details)
    and the payee details for the invoice (see "Invoice details").
  - `<client>/billable.md`: what counts as billable for that client, the
    rulings from earlier sessions, and the calibration figures. Private.
  - `ledger.json`: every session: interval, hours, rate, amount, invoice
    number, status (`draft`, `reported`, `sent`, `paid`), dates sent and paid.
  - `<client>/session-NN/`: the session's working files:
    - `chunks-raw.txt`: what fzclaude returned.
    - `all-chunks.tsv`: every chunk of the interval in the BTF category.
    - `nodes.tsv`: one row per Node, with the decision, who made it and a
      note.
    - `chunks.tsv`: chunks of `mixed` Nodes, decided one by one.
    - `section.txt`: the accounting section for the accounting document.
    - `invoice.html`: the invoice, from which the PDF is printed.

The Log data comes only through fzclaude: `fzclaude log --btf WORK --chunks`
gives chunk ID, minutes, Boolean Tag Flag category and Node. The WORK
category is found as in the day review. Chunks whose Node is outside
fzclaude's scope are never included. A test over 2025-09-25 to 2026-12-15
found less than 1% of the Challenge work outside WORK chunks. That is
accepted: the process relies on the WORK flag.

## The steps (for `ccf-bec`)

1. **See where things stand.**
   `invoicing.py status` lists the sessions and says from when the time is not
   yet invoiced. It also flags gaps and overlaps between sessions, and invoices
   sent but not marked paid.

2. **Start the session.** `invoicing.py start [--to YYYYmmddHHMM]`
   - The interval runs from the end of the last session to `--to` (default:
     today at 00:00). An open chunk is left out.
   - `nodes.tsv` lists the Nodes of the WORK chunks, largest first.
   - Decisions from the previous session are carried over (source `prev`), with
     their notes but without the `CHECK:` marks, since they were reviewed.
     Only new Nodes are `?`.
   - Chunk decisions made in earlier sessions are carried over too. These are
     chunks after the end of a session that ended early to stay within a
     budget.
   - `start --redo` lists the chunks of an unsent session again (e.g. with a
     new `--to`) and keeps the decisions already made.

3. **Claude makes the first pass** (see "How Claude does the first pass"):
   - Each Node in `nodes.tsv` gets `yes`, `no` or `mixed`.
   - The chunks of mixed Nodes in `chunks.tsv` get `yes` or `no`, up to about
     where the budget ends the session (see `fit` below).
   - Every judgement call gets a note starting with `CHECK:`.
   - `invoicing.py check [--to <end>] [--list 30]` shows progress and the next
     undecided items.

4. **Randal reviews it in the browser.**
   `~/src/formalizer/tools/system/invoicing/review.py`
   opens a page on this machine (http://127.0.0.1:8713/, or the next free port; fzclaude-web uses 8712). Stop it with Ctrl-C.
   - **At the top:** the amount and hours up to the session's end. A second
     amount shows what it would be if every undecided item turned out `yes`.
     You can also choose the end here (the date the session ends, at 00:00).
   - **Nodes tab:** every Node, with its decision, hours, chunks,
     description, note and who decided.
     - You can filter by decision, by who decided, or to judgement calls only
       (`CHECK:`), and search the text.
     - Changing a decision or editing a note is saved at once, with yourself
       as the one who decided.
     - Each Node ID opens the Node in the Formalizer.
   - **Chunks of mixed Nodes tab:** the same for each chunk. Each chunk opens
     the Log at that chunk, so you can read what was done.
   - **Months tab:** billable hours per month and the amount so far at the
     end of each month. "End after this month" ends the session at that month's end.

   `invoicing.py fit --max-amount 6000` gives the same month-by-month view in
   the terminal, and suggests the latest end within the budget.

5. **(Optional) Decide more mixed chunks.** If the end moves later than the
   chunks decided so far, Claude decides the next ones (step 3), and Randal
   reviews them in the page.

6. **Make the report.** `invoicing.py report [--to <end>]`
   - It refuses while anything before the end is still `?`.
   - The end is `--to` if given, else the end chosen on the review page, else
     the full interval. The next session starts at that end.
   - It writes `section.txt` in the format of the accounting document: the
     selected chunk IDs, minutes per day as `YYYYmmdd: sum([...]) = N mins`,
     the compact `YYYYmmdd, N` list, total minutes and hours.
   - It prints hours × rate = amount and records them in the ledger.

7. **Add the section to the accounting document.** For `ccf-bec` that is
   "Collecting Log details for account of Brain Emulation Challenge work
   (Randal)". Its link is `accounting_doc` in `config.json`, and
   `invoicing.py status` prints it. It is kept out of this public README.
   - Claude appends it with the Google Docs connector: `section.txt` as is,
     at the end of the document, with its first line in the Heading 3 style
     like the earlier "Accounting session #N: From ... to ..." headings. The
     rest is Normal text, one paragraph per line, as in the earlier sessions.
   - Claude then reads the document back and checks that the text matches
     `section.txt`.
   - By hand: paste `section.txt` at the end and make its first line Heading 3.

8. **Make the invoice.** `invoicing.py invoice [--number YYYY-NN] [--date YYYY-MM-DD]`
   - It writes `invoice.html` in the session folder and prints it to
     `~/images/notes/Invoice-YYYY-NN.pdf` with headless Chrome.
   - Page 1 is the invoice, in the layout of the earlier Canva invoices.
     Page 2 is the attachment: minutes per day, by month.
   - The number is the next one of the year in the ledger (from session #6
     on; Invoice-2025-01 to -03 were made in Canva).
   - The quantity is the hours of the report, to two decimals. `--whole-hours`
     rounds them, as Invoice-2025-03 did.
   - It records the invoice number, PDF, hours and amount billed in the
     ledger. `--force` makes it again.
   - Look at the PDF before sending it.

9. **Send it.** Send the PDF to the person in `send_to`, the way `send_how`
   says, and tell the people in `also_tell` (all in `config.json`).
   Then record it: `invoicing.py sent [--date YYYY-MM-DD]`. The invoice number
   and PDF come from step 8.

10. **When it's paid:** `invoicing.py paid [--session N] [--date YYYY-MM-DD]`.
    - To fill in an older session's invoice number or date sent, run
      `invoicing.py sent --session N [--invoice Invoice-YYYY-NN] --date YYYY-MM-DD`.
      A session already marked paid stays paid.
    - Running `paid` again corrects the date paid.

11. **Log it** on the invoicing Node. Claude proposes the note with
    `fzclaude note <node> --text ...`: the interval, hours, amount, the links
    to the invoice and the accounting document, any new ruling, and this
    README. Randal applies it. Each invoice gets its own Node, made from the
    previous one (session #5: 20250626113532.1, session #6:
    20260912135518.1). Claude needs it in fzclaude scope.

## Invoice details

The `invoice` command takes these from `config.json` (private, never in the
repository):

- top level, `payee`:
  - `name` and `address`: the header line.
  - `payment`: the payment lines under REMARKS. `**text**` in a line is set
    in bold (the account and routing numbers). Bank transfer only, no PayPal
    (Randal's choice, session #6).
  - `signature_image`: the path of an image of the signature, put under the
    date.
  - `signature`: the lines under the signature.
- per client:
  - `send_to`, `send_how`, `also_tell`: who gets the invoice, how, and who
    else to tell.
  - `bill_to`: the lines under BILL TO.
  - `particulars`: the item, such as "Brain Emulation Challenge".
  - `particulars_prefix`: text before the period, such as "Dev. ".
  - `invoice_dir`: where the PDF goes (default `~/images/notes`).

## What counts as billable

Each client's rules are in a private file, `<data>/<client>/billable.md`
(for `ccf-bec`: `~/.formalizer/invoicing/ccf-bec/billable.md`). It holds:
- what is and isn't billable, with the projects, people and edge cases;
- the rulings Randal made in earlier sessions;
- the calibration figures from earlier sessions.

These name people and organizations, so they stay out of this public README.
Read the file before the first pass, and add every new ruling to it.

Decide by Node:
- `yes` when (nearly) all of the Node's work is Challenge work.
- `no` when none of it is, or (nearly) none.
- `mixed` for container Nodes whose chunks vary, and for events and calls
  that may or may not have been about the Challenge. The main ones are CCF
  Coworking Session and Communication Protocol (email and chats).

## How Claude does the first pass

This is how session #6 was done.

1. **Calibrate on earlier sessions.**
   - The accounting document lists the chunk IDs selected in every earlier
     session. Collect them, and fetch the WORK chunks of those intervals with
     `fzclaude log --since <from> --until <to> --btf WORK --chunks --max 1000000`.
   - Per Node, compute the share of chunks and minutes that was selected.
   - Nodes always selected → `yes`. Never selected → `no`. Partly selected →
     `mixed`.
   - The figures of earlier sessions are in the client's `billable.md`.
2. **Decide the new Nodes** from their descriptions (the `nodes.tsv`
   column), and from `fzclaude node <id>` (superiors, full text) where the
   description is not clear. A superior such as Data Science, NETMORPH-CONFIGURATION
   or METRICS-AND-SCORES usually settles it.
3. **Write the decisions** with a small script into `nodes.tsv`, with source
   `claude` and a note for every judgement call (`CHECK: ...`). Leave
   everything not listed as `no`. Keep the script with the session's files.
4. **Decide the mixed chunks** up to about where the budget ends the
   session.
   - Split them into batches of about 40 chunks (by Node and period) in
     `mixed-batches/<name>.tsv`, one `chunk<TAB>minutes<TAB>node` per line.
   - Give each batch to a subagent, using the brief in `subagent-brief.md`,
     filled in with the rules in `billable.md` and the calibration rate of
     the batch's Node. Each subagent
     reads the entries with
     `fzclaude log --node <id> --since <from> --until <to> --btf WORK --full`
     and writes `mixed-batches/<name>.out.tsv` with
     `chunk<TAB>yes|no<TAB>reason` lines. It reports its hardest calls.
   - Check that every chunk came back. Put `CHECK: ` in front of the reasons
     for the hardest calls and for anything the batches decided
     inconsistently. Then load them:
     `invoicing.py import mixed-batches/*.import.tsv`.
     The import keeps any decision Randal already made.
5. **Run `fit`** and tell Randal the amount, where the budget ends the
   session, and the main judgement calls. Then Randal starts the review page.

In later sessions, most Node decisions carry over (source `prev`), so steps 1
and 2 shrink to the new Nodes.

## History

- Sessions #1 to #5 (2025-02-05 to 2025-09-25) were made by hand. The Log
  interval went through the WORK filter and the chunks were ticked one by one,
  then the Time Reporting page made the sums. They were entered with
  `invoicing.py record`. Session #5 is Invoice-2025-03 (Node
  20250626113532.1). The invoice numbers of sessions #1 to #4 were not
  recorded.
- Session #6 (Node 20260912135518.1) is the first done with this tool.
  - It started on 2025-09-25, more than a year after the last invoice.
  - Randal asked to keep the invoice within a budget limit, so the session ends early, and the rest goes into session
    #7.
  - It ended at 2026-06-01 with Invoice-2026-01, the first invoice made with
    the `invoice` command instead of Canva.
  - Invoice-2025-03 billed its hours rounded up to whole hours. The ledger
    keeps both: `hours`/`amount` from the report, and
    `invoiced_hours`/`invoiced_amount` as billed.
