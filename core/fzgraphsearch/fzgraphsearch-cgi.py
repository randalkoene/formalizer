#!/usr/bin/python3
#
# Randal A. Koene, 20210227
#
# This CGI handler provides web form access to fzgraphsearch.

# Import modules for CGI handling 
try:
    import cgitb; cgitb.enable()
except:
    pass
import sys, cgi, os
sys.stderr = sys.stdout
from time import strftime
import traceback
from io import StringIO
from traceback import print_exc
from subprocess import Popen, PIPE

# cgitb.enable()
# cgitb.disable()
# cgitb.enable(display=0, logdir="/tmp/test_python_cgiformget.log")

searchresultsNNL = 'fzgraphsearch_cgi'

# Create instance of FieldStorage 
form = cgi.FieldStorage()

# Get data from fields
verbose = form.getvalue('verbose')
searchstring = form.getvalue('searchstring')
case_sensitive = form.getvalue('case_sensitive')
t_created_from = form.getvalue('t_created_from')
t_created_through = form.getvalue('t_created_through')
created_today = form.getvalue('today')
if created_today:
    from datetime import date
    t_created_from = date.today().strftime('%Y%m%d')
    t_created_through = t_created_from

completion_lower = form.getvalue('completion_lower')
completion_upper = form.getvalue('completion_upper')
hours_lower = form.getvalue('hours_lower')
hours_upper = form.getvalue('hours_upper')
TD_lower = form.getvalue('TD_lower')
TD_upper = form.getvalue('TD_upper')
tdprop_lower = form.getvalue('tdprop_lower')
tdprop_upper = form.getvalue('tdprop_upper')
repeats = form.getvalue('repeats')
tdpatt_lower = form.getvalue('tdpatt_lower')
tdpatt_upper = form.getvalue('tdpatt_upper')

tdbinpatt_unspecified = form.getvalue('tdbinpatt_unspecified')
tdbinpatt_inherit = form.getvalue('tdbinpatt_inherit')
tdbinpatt_variable = form.getvalue('tdbinpatt_variable')
tdbinpatt_fixed = form.getvalue('tdbinpatt_fixed')
tdbinpatt_exact = form.getvalue('tdbinpatt_exact')

sup_self = form.getvalue('sup_self')
sup_none = form.getvalue('sup_none')
sup_min = form.getvalue('sup_min')

subtree = form.getvalue('subtree')
nnltree = form.getvalue('nnltree')

btf = form.getvalue('btf')
btf_nnl = form.getvalue('btf_nnl')

excerpt_size = form.getvalue('excerpt_size')
countby = form.getvalue('countby')

# Nodes worked on: Nodes with Log chunks in this interval (dates as YYYY-MM-DD or YYYYmmdd)
logged_from = form.getvalue('logged_from')
logged_through = form.getvalue('logged_through')

draggable = form.getvalue('draggable')
suggest = form.getvalue('suggest')

def append_to_str(strval: str) -> str:
    parval = eval(strval)
    if parval:
        return strval+'='+parval+'&' # you should NOT put double quotes around this, because a GET URL string does not want those (for more see url_encode() in fzdashboard:render.cpp)
    else:
        return ''

search_recreate_str = append_to_str('searchstring')
search_recreate_str += append_to_str('case_sensitive')
search_recreate_str += append_to_str('t_created_from')
search_recreate_str += append_to_str('t_created_through')
search_recreate_str += append_to_str('completion_lower')
search_recreate_str += append_to_str('completion_upper')
search_recreate_str += append_to_str('hours_lower')
search_recreate_str += append_to_str('hours_upper')
search_recreate_str += append_to_str('TD_lower')
search_recreate_str += append_to_str('TD_upper')
search_recreate_str += append_to_str('tdprop_lower')
search_recreate_str += append_to_str('tdprop_upper')
search_recreate_str += append_to_str('repeats')
search_recreate_str += append_to_str('tdpatt_lower')
search_recreate_str += append_to_str('tdpatt_upper')
search_recreate_str += append_to_str('sup_self')
search_recreate_str += append_to_str('sup_none')
search_recreate_str += append_to_str('sup_min')
search_recreate_str += append_to_str('subtree')
search_recreate_str += append_to_str('nnltree')
search_recreate_str += append_to_str('btf')
search_recreate_str += append_to_str('btf_nnl')
search_recreate_str += append_to_str('excerpt_size')
search_recreate_str += append_to_str('countby')
search_recreate_str += append_to_str('logged_from')
search_recreate_str += append_to_str('logged_through')
if search_recreate_str.endswith('&'):
    search_recreate_str = search_recreate_str[:-1]

#<link rel="stylesheet" href="https://www.w3schools.com/w3css/4/w3.css">
graphsearch_results_head = '''Content-type:text/html

<html>
<head>
<link rel="stylesheet" href="/fz.css">
<link rel="stylesheet" href="/fzuistate.css">
<link rel="stylesheet" href="/bluetable.css">
<title>FZ: Graph Search - Results</title>
<style>
table.batchmodify {
  border-collapse: collapse;
  border: 1px solid #AAAAAA;
}

table.batchmodify th, table.batchmodify td {
  border: 1px solid #AAAAAA;
  padding: 8px;
}
</style>
</head>
<body>
<script type="module" src="/fzuistate.js"></script>
'''

graphsearch_results_tail = '''

<hr>

<p>[<a href="/index.html">fz: Top</a>]</p>

</body>
</html>
'''

def try_command_call(thecmd) -> bool:
    try:
        p = Popen(thecmd,shell=True,stdin=PIPE,stdout=PIPE,close_fds=True, universal_newlines=True)
        (child_stdin,child_stdout) = (p.stdin, p.stdout)
        child_stdin.close()
        result = child_stdout.read()
        child_stdout.close()
        print(result)
        #print(result.replace('\n', '<BR>'))
        return True

    except Exception as ex:                
        print(ex)
        f = StringIO()
        print_exc(file=f)
        a = f.getvalue().splitlines()
        for line in a:
            print(line)
        return False


def clear_NNL(listname: str) -> bool:
    clearcmd = f"./fzgraph -q -E STDOUT -L delete -l '{listname}'"
    return try_command_call(clearcmd)


def Graph_search(searchstr: str, listname: str) -> bool:
    searchcmd = f"./fzgraphsearch -q -E STDOUT -l '{listname}'"
    tdpropbinpatlist = ''
    if tdbinpatt_unspecified:
        tdpropbinpatlist += 'u,'
    if tdbinpatt_inherit:
        tdpropbinpatlist += 'i,'
    if tdbinpatt_variable:
        tdpropbinpatlist += 'v,'
    if tdbinpatt_fixed:
        tdpropbinpatlist += 'f,'
    if tdbinpatt_exact:
        tdpropbinpatlist += 'e,'
    if len(tdpropbinpatlist)>0:
        tdpropbinpatlist = tdpropbinpatlist[:-1]
        searchcmd += f" -b '{tdpropbinpatlist}'"

    if searchstr:
        searchcmd += f" -s '{searchstr}'"
    if (case_sensitive != "on"):
        searchcmd += " -z"
    if t_created_from:
        searchcmd += f" -i '{t_created_from}0000'"
    if t_created_through:
        searchcmd += f" -I '{t_created_through}2359'"
    if completion_lower:
        try:
            searchcmd += f" -c {float(completion_lower):.3f}"
        except:
            print(f'Unable to convert completion_lower ({completion_lower}) to float.')
            return False
    if completion_upper:
        try:
            searchcmd += f" -C {float(completion_upper):.3f}"
        except:
            print(f'Unable to convert completion_upper ({completion_upper}) to float.')
            return False
    if hours_lower:
        try:
            searchcmd += f" -m {int(float(hours_lower) * 60)}"
        except:
            print(f'Unable to convert hours_lower ({hours_lower}) to integer minutes.')
            return False
    if hours_upper:
        try:
            searchcmd += f" -M {int(float(hours_upper) * 60)}"
        except:
            print(f'Unable to convert hours_upper ({hours_upper}) to integer minutes.')
            return False
    if TD_lower:
        searchcmd += f" -t {TD_lower}"
    if TD_upper:
        searchcmd += f" -T {TD_upper}"
    if tdprop_lower:
        searchcmd += f" -p {tdprop_lower}"
        if not tdprop_upper:
            searchcmd += f" -P {tdprop_lower}"
    if tdprop_upper:
        searchcmd += f" -P {tdprop_upper}"
        if not tdprop_lower:
            searchcmd += f" -p {tdprop_upper}"
    if repeats:
        if (repeats == "true"):
            searchcmd += " -r"
        else:
            if (repeats == "false"):
                searchcmd += " -R"
    if tdpatt_lower:
        searchcmd += f' -d {tdpatt_lower}'
        if not tdpatt_upper:
            searchcmd += f' -D {tdpatt_lower}'
    if tdpatt_upper:
        searchcmd += f' -D {tdpatt_upper}'
        if not tdpatt_lower:
            searchcmd += f' -d {tdpatt_upper}'

    if sup_self:
        searchcmd += ' -S self'
    if sup_none:
        searchcmd += ' -S 0'
    if sup_min:
        if int(sup_min)>0:
            searchcmd += f' -S {sup_min}+'

    if subtree:
        searchcmd += f' -B {subtree}'
    if nnltree:
        searchcmd += f' -N {nnltree}'

    if btf:
        searchcmd += f' -F {btf}'
    if btf_nnl:
        searchcmd += f' -f {btf_nnl}'

    if excerpt_size:
        searchcmd += f' -X {excerpt_size}'
        if countby:
            searchcmd += f':{countby}'

    if verbose:
        searchcmd += ' -V'

    print(f'thecmd = {searchcmd}')
    return try_command_call(searchcmd)


def date_stamp(datestr: str) -> str:
    '''YYYY-MM-DD (from an HTML date input) or YYYYmmdd as YYYYmmdd, or '' if not a valid date.'''
    from datetime import datetime
    datestr = datestr.strip().replace('-', '')
    try:
        datetime.strptime(datestr, '%Y%m%d')
    except ValueError:
        return ''
    return datestr


def Logged_Nodes(t_from: str, t_through: str):
    '''Nodes with Log chunks that opened from day t_from through day t_through (YYYYmmdd),
    as a list of (Node ID, minutes, chunks, latest chunk ID), most minutes first.
    None if fzloghtml fails.'''
    import re, subprocess
    template = 'STR:{{ chunk_id }} {{ node_id }} {{ t_mins }}\n'
    thecmd = ['./fzloghtml', '-1', t_from+'0000', '-2', t_through+'2359', '-T', template,
              '-o', 'STDOUT', '-N', '-q', '-E', 'STDOUT', '-W', 'STDOUT']
    print(f'thecmd = {" ".join(thecmd)}')
    try:
        res = subprocess.run(thecmd, capture_output=True, timeout=120)
    except Exception as ex:
        print(ex)
        return None
    out = res.stdout.decode(errors='replace')
    if res.returncode != 0:
        print(out)
        return None
    pattern = re.compile(r'^([0-9]{12}) ([0-9]{14}\.[0-9]+)(?: ([0-9]+))?$')
    nodes = {}
    for line in out.split('\n'):
        m = pattern.match(line.strip())
        if not m:
            continue
        cid, nid, mins = m.groups()
        mins = int(mins) if mins else 0
        if nid in nodes:
            nodes[nid][0] += mins
            nodes[nid][1] += 1
            nodes[nid][2] = max(nodes[nid][2], cid)
        else:
            nodes[nid] = [mins, 1, cid]
    return sorted([ (nid, v[0], v[1], v[2]) for nid, v in nodes.items() ], key=lambda x: -x[1])


def fill_NNL(listname: str, nodeids: list) -> bool:
    fillcmd = f"./fzgraph -q -E STDOUT -L add -l '{listname}' -S '{','.join(nodeids)}'"
    return try_command_call(fillcmd)


def Call_Error(msg: str):
    print('-->')
    print(f'<b>Error: {msg} See page source view for call output.</b>')
    print(graphsearch_results_tail)
    sys.exit(0)   

NNLFORMHEAD='''
<form action="/cgi-bin/fzeditbatch-cgi.py" method="post">
<table class="batchmodify"><tbody>
<tr><td>
Select All<input onclick="toggle(this);" type="checkbox" /> - select checkboxes of all search results shown<br>
</td></tr>
<tr><td>
<table class="batchmodify"><tbody>
<tr><td><input type="radio" id="filter" name="batchmodify" value="filter"> <label for="filter">filter</label></td><td> - keep only selected in search results NNL and redisplay</td>
<tr><td><input type="radio" id="unspecified" name="batchmodify" value="unspecified"> <label for="unspecified">unspecified</label></td><td> - convert selected to unspecified target date (UTD) Nodes</td>
<tr><td><input type="radio" id="uniqueTD" name="batchmodify" value="uniqueTD"> <label for="uniqueTD">unique target dates</label></td><td> - modify selected to ensure unique target dates</td>
</tbody></table>
<P>
<input type="submit" name="action" value="batchmodify"><br>
</td></tr>
</td></tr>
</tbody></table>
<P>
'''

CHECKALLJS='''
<script language="JavaScript">
function toggle(source) {
var checkboxes = document.querySelectorAll('input[type="checkbox"]');
for (var i = 0; i < checkboxes.length; i++) {
if (checkboxes[i] != source)
checkboxes[i].checked = source.checked;
}
}
</script>
'''

DRAGGABLEJS='''<script type="text/javascript" src="/draggable_rows.js"></script>
'''

# Note: The apply_td_updates() function is in draggable_rows.js. There,
#       after confirmation, it calls fzeditbatch-cgi.py with the
#       action 'targetdates'.
TDUPDATEBUTTON='''
<button id="tdupdatebtn" class="button button1" onclick="apply_td_updates();">Apply TD Updates</button>
&rarr; Drag up and down within Node description column, then click "Apply TD Updates" to update target date order.
'''

# Suggested order (utdorder), used with draggable=on&suggest=on. The rows are shown in the
# suggested order and receive the existing target dates in that order (the set of target dates
# stays the same); rows with a new target date are marked as modified, so Apply TD Updates
# works as after dragging. See tools/system/utdorder/README.md.
SUGGESTNOTE='''
<p><b>Suggested order.</b> Rows with a new target date are shown in red; under each description:
its old position and why it moved. Drag to adjust, then Apply TD Updates. (Rules: urgent for a
fixed or exact superior due within 14 days; a team member as dependency; priority hints; the rest
as before; and always after its own dependencies.)</p>
'''

SUGGESTJS='''<script>
(function() {
  const order = %s;
  const table = document.getElementById("nodedata");
  const tbody = table.tBodies[0];
  const rows = Array.from(tbody.rows);
  const byId = {};
  rows.forEach(r => { byId[r.id] = r; });
  const tds = rows.map(r => r.cells[3].textContent.trim()).sort();
  let k = 0;
  order.forEach(o => {
    const row = byId[o.id];
    if (!row) return;
    tbody.appendChild(row);
    const newtd = tds[k];
    if (row.cells[3].textContent.trim() !== newtd) {
      row.cells[3].textContent = newtd;
      row.cells[3].classList.add("high_req");
      row.dataset.modifiedTd = true;
    }
    const note = document.createElement("div");
    note.style.fontSize = "smaller";
    note.textContent = "was #" + o.from + (o.reason ? " \u2014 " + o.reason : "");
    row.cells[7].appendChild(note);
    k++;
  });
})();
</script>
'''


def suggested_order_json() -> str:
    """The suggested order as a JSON list, or '[]' if utdorder fails."""
    try:
        p = Popen(f"./utdorder -q -j -E STDOUT -L '{searchresultsNNL}'", shell=True, stdout=PIPE,
                  close_fds=True, universal_newlines=True)
        out, _ = p.communicate()
        start, end = out.find('['), out.rfind(']')
        if start < 0 or end < start:
            print(f'<!-- utdorder output: {out} -->')
            return '[]'
        return out[start:end+1]
    except Exception as ex:
        print(f'<!-- utdorder failed: {ex} -->')
        return '[]'


def render_search_results():
    print(graphsearch_results_head)

    print(f'<!-- Search filter expression used: {search_recreate_str} -->')

    print(f'<!-- Clear_NNL({searchresultsNNL}) output')
    if not clear_NNL(searchresultsNNL):
        Call_Error('Unable to clear Named Node List.')
    else:
        print('-->')

    if logged_from:
        # Nodes worked on: the Nodes of Log chunks in the interval, instead of a Graph search.
        t_from = date_stamp(logged_from)
        t_through = date_stamp(logged_through) if logged_through else date_stamp(strftime('%Y%m%d'))
        if (not t_from) or (not t_through):
            print('<!--')
            Call_Error(f'Invalid Log interval dates ({logged_from}, {logged_through}).')
        print(f'<!-- Logged_Nodes({t_from},{t_through}) output')
        logged = Logged_Nodes(t_from, t_through)
        if logged is None:
            Call_Error('Unable to get Log chunks for the interval.')
        print('-->')
        if logged:
            print(f'<!-- fill_NNL({searchresultsNNL}) output')
            # The shown list is in Log order of the most recent chunk of each Node.
            by_latest = sorted(logged, key=lambda x: x[3])
            if not fill_NNL(searchresultsNNL, [ nid for nid, mins, chunks, latest in by_latest ]):
                Call_Error('Unable to add Nodes to Named Node List.')
            print('-->')
        total_mins = sum([ mins for nid, mins, chunks, latest in logged ])
        total_chunks = sum([ chunks for nid, mins, chunks, latest in logged ])
        print(f'<p><b>Nodes worked on from {t_from} through {t_through}:</b> {len(logged)} Nodes, {total_chunks} Log chunks, {total_mins/60:.1f} hours. Listed below in the order of the most recent Log chunk of each Node.</p>')
        if not logged:
            print(graphsearch_results_tail)
            return
        print('<details><summary>Time per Node (most first)</summary>')
        print('<table class="batchmodify"><tbody><tr><th>Node</th><th>hours</th><th>chunks</th><th>latest chunk</th><th>Log</th></tr>')
        for nid, mins, chunks, latest in logged:
            loglink = f'/cgi-bin/fzloghtml-cgi.py?node={nid}&startfrom={t_from}0000&endbefore={t_through}2359'
            print(f'<tr><td><a href="/cgi-bin/fzlink.py?id={nid}">{nid}</a></td><td>{mins/60:.2f}</td><td>{chunks}</td><td><a href="/cgi-bin/fzlink.py?id={latest}">{latest}</a></td><td><a href="{loglink}" target="_blank">Log</a></td></tr>')
        print('</tbody></table></details>')
    else:
        # *** should add t_created_from and t_created_through here
        # Note: This step just creates a list of Nodes in searchresultsNNL, this does not render.
        print(f'<!-- Graph_search("{searchstring}",{searchresultsNNL}) output')
        if not Graph_search(searchstring, searchresultsNNL):
            Call_Error('Search returned error.')
        else:
            print('-->')

    print('<!-- Render search results Named Node List -->')
    if draggable:
        print(TDUPDATEBUTTON)
        if suggest:
            print(SUGGESTNOTE)
    print(NNLFORMHEAD)
    print('<table id="nodedata" class="blueTable"><tbody>')
    # *** This next command needs to be able to adjust to btf_nnl
    if btf_nnl:
        rendercmd = f"./fzgraphhtml -q -e -L '{searchresultsNNL}' -N all -S '{btf_nnl}' -c -o STDOUT -E STDOUT"
    else:
        rendercmd = f"./fzgraphhtml -q -e -L '{searchresultsNNL}' -N all -c -o STDOUT -E STDOUT"
    try_command_call(rendercmd)
    print('</tbody></table>')
    print('</form>')
    print(CHECKALLJS)

    if draggable:
        print(DRAGGABLEJS)
        if suggest:
            print(SUGGESTJS % suggested_order_json())

    print(graphsearch_results_tail)


if __name__ == '__main__':

    render_search_results()

    sys.exit(0)
