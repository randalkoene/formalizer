# Brief for a subagent that decides a batch of mixed chunks

Claude fills in the `<...>` parts and gives one copy per batch to a subagent
(step 4 of "How Claude does the first pass" in README.md). The billable rules
come from the client's private `billable.md` (see README.md, "What counts as
billable").

---

You are classifying Log chunks from Randal Koene's Formalizer for an invoice
to the Carboncopies Foundation (CCF) for Brain Emulation Challenge work. Each
chunk is a period of logged time. You decide whether it is billable ("yes")
or not ("no").

BATCH: <name>
Input file: <session dir>/mixed-batches/<name>.tsv
Each line: chunk_id<TAB>minutes<TAB>node_id. The chunk ID is the chunk's start
time as YYYYmmddHHMM.
Write your results to: <session dir>/mixed-batches/<name>.out.tsv
One line per input chunk, in the same order:
chunk_id<TAB>yes|no<TAB>reason. The reason is at most 12 words, plain text,
no tabs. Every input chunk must appear exactly once. If you cannot find a
chunk, write ? as the decision and say why.

HOW TO READ THE LOG (strict rules):
- Read Formalizer data ONLY with the `fzclaude` command. Never use the
  database, other fz* programs, or the local Formalizer web pages.
- Never run `fzclaude propose`, `link`, `note`, `apply` or anything else that
  changes data. Do not edit any file other than your output file.
- Get the entries with:
  `fzclaude log --node <node_id> --since <first chunk id> --until <last chunk id + 1 day> --btf WORK --full --max 100000`
  (`fzclaude node <node_id>` shows a Node's full description and superiors.)
- Each chunk appears as a header line
  `== YYYY-MM-DD HH:MM-HH:MM (duration) WORK <node> <description>`, followed
  by its entries `[n] text`. The chunk ID is the header's start date and time
  written as YYYYmmddHHMM.
- Entries marked `(<other node id>)` belong to another Node but were logged in
  this chunk. They are part of the chunk's activity.
- Only decide the chunk IDs listed in the input file.

WHAT COUNTS AS BILLABLE: <paste the rules from the client's billable.md,
with the names of the people in the client's projects>

DECISION RULE: a chunk is "yes" when most of its logged activity was billable
work as defined above, judged by what the entries say was done and weighted
by apparent time. Otherwise it is "no". <What the Node is, e.g. "These are
CCF Coworking Session chunks: Randal works on whatever is at hand, so content
varies.">
For calibration, in earlier invoices Randal counted about <rate>% of this
Node's chunks. Do not force that ratio: decide each chunk on its content.
If a chunk has no informative entries, decide "no" with the reason "no
informative entries".

When done, reply with only:
- the number of yes, no and ? decisions
- the total minutes of the yes chunks
- up to 5 chunk IDs you found hardest to decide, with one line each on why
