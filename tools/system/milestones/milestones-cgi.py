#!/usr/bin/python3
#
# Randal A. Koene, 20261128
#
# CGI script to run milestones (Milestone target dates that follow their
# dependencies) from the browser, and to show its latest report.
#
# Modes (GET or POST):
#   (none)               show the latest report and the run buttons
#   run=dryrun           milestones -d   (show what would change)
#   run=update           milestones -u   (set the dates and write the report)
#   run=explain&node=ID  milestones -n ID (how one Milestone's date is found)
#   help=true            this help

import re
import html
import os
import sys
from datetime import datetime
from subprocess import Popen, PIPE

try:
    import cgitb; cgitb.enable()
except:
    pass
import cgi

sys.stderr = sys.stdout

REPORT_FILE = '/var/www/webdata/formalizer/milestones-report.txt'
NODE_ID_RE = re.compile(r'^\d{14}\.\d+$')

form = cgi.FieldStorage()
run = form.getvalue('run')
node = form.getvalue('node')
showhelp = form.getvalue('help')

PAGEHEAD = '''Content-type:text/html

<html>
<head>
<link rel="stylesheet" href="/fz.css">
<link rel="stylesheet" href="/fzuistate.css">
<title>fz: Milestones</title>
</head>
<body>
<script type="module" src="/fzuistate.js"></script>
<style type="text/css">
.map {
    font-family: "Lucida Sans Typewriter", monospace;
    font-size: 12px;
    background-color: var(--bgcolor-textarea);
    color: var(--fgcolor-textarea);
    padding: 4px;
}
</style>
<h1>Milestone target dates</h1>
<p>Variable and unspecified Milestones get the latest target date of their open work
(they move earlier only by at least 7 days; check that Milestones moved earlier have Nodes for all their work).
Fixed and exact Milestones keep their dates and are reported when their work is scheduled later.
Run this after that day's <code>fzupdate -u</code>, as part of the weekly update
(<a href="/cgi-bin/fzlink.py?id=20240603105017.1" target="_blank">Node 20240603105017.1</a>).
[<a href="/cgi-bin/milestones-cgi.py?help=true">help</a>]</p>
<p><b>Before Update (-u), make a database backup</b>: an update can change the target dates of
many Milestones at once. <button type="button" class="button button1" onclick="window.open('/cgi-bin/fzbackup-from-web-cgi.py','_blank');">Make a backup</button>
(<a href="/cgi-bin/fzbackup-cgi.py?action=show" target="_blank">Backups page</a>).
The report's old and new dates are also a record for undoing single changes.</p>
'''

FORMS = '''<form action="/cgi-bin/milestones-cgi.py" method="post" style="display:inline;">
<input type="hidden" name="run" value="dryrun">
<input type="submit" class="button button2" value="Dry run (-d)">
</form>
<form action="/cgi-bin/milestones-cgi.py" method="post" style="display:inline;" onsubmit="return confirm('Set the target dates of variable and unspecified Milestones now? Make a database backup first.');">
<input type="hidden" name="run" value="update">
<input type="submit" class="button button1" value="Update (-u)">
</form>
<form action="/cgi-bin/milestones-cgi.py" method="get" style="display:inline;">
<input type="hidden" name="run" value="explain">
Milestone ID: <input type="text" name="node" size="20" placeholder="YYYYmmddHHMMSS.n">
<input type="submit" class="button button2" value="Explain (-n)">
</form>
'''

HELP = '''<h2>milestones-cgi API</h2>
<ul>
<li>(no arguments): show the latest report and the run buttons.
<li><code>run=dryrun</code>: <code>milestones -d</code>, show what would change, change nothing.
<li><code>run=update</code>: <code>milestones -u</code>, set the dates and write the report.
<li><code>run=explain&amp;node=ID</code>: <code>milestones -n ID</code>, show how one Milestone's date is found.
<li><code>help=true</code>: this help.
</ul>
<p>The rules are in <code>tools/system/milestones/README.md</code>.</p>
'''

PAGETAIL = '''<hr>
<p>[<a href="/index.html">fz: Top</a>] [<a href="/system.html">System</a>]</p>
</body>
</html>
'''


LINK_ID_RE = re.compile(r'\b(\d{14}\.\d+)\b')


def linked(text: str) -> str:
    """HTML-escape the program output and make every Node ID an fzlink.py link (new tab)."""
    return LINK_ID_RE.sub(r'<a href="/cgi-bin/fzlink.py?id=\1" target="_blank">\1</a>', html.escape(text))


def run_milestones(args: list) -> int:
    thecmd = ['./milestones', '-E', 'STDOUT', '-W', 'STDOUT'] + args
    print(f'<!-- thecmd = {html.escape(" ".join(thecmd))} -->')
    try:
        p = Popen(thecmd, stdout=PIPE, stderr=PIPE, close_fds=True, universal_newlines=True)
        out, err = p.communicate()
        print('<div class="map"><pre>')
        print(linked(out))
        if err:
            print('Error:\n' + html.escape(err))
        print('</pre></div>')
        return p.returncode
    except Exception as ex:
        print(f'<p><b>Unable to run milestones: {html.escape(str(ex))}</b></p>')
        return -1


def show_report():
    try:
        mtime = datetime.fromtimestamp(os.path.getmtime(REPORT_FILE)).strftime('%Y-%m-%d %H:%M')
        with open(REPORT_FILE, 'r') as f:
            report = f.read()
    except OSError:
        print('<p>No report yet. Run an update to make one.</p>')
        return
    print(f'<h2>Latest report (written {mtime})</h2>')
    print('<div class="map"><pre>')
    print(linked(report))
    print('</pre></div>')


if __name__ == '__main__':
    print(PAGEHEAD)
    print(FORMS)

    if showhelp:
        print(HELP)
    elif run == 'dryrun':
        print('<h2>Dry run</h2>')
        run_milestones(['-d'])
    elif run == 'update':
        print('<h2>Update</h2>')
        run_milestones(['-u'])
    elif run == 'explain':
        if node and NODE_ID_RE.match(node.strip()):
            print(f'<h2>Milestone {html.escape(node.strip())}</h2>')
            run_milestones(['-n', node.strip()])
        else:
            print('<p><b>Please give a Node ID (YYYYmmddHHMMSS.n).</b></p>')
    else:
        show_report()

    print(PAGETAIL)
