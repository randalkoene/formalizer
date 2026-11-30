#!/usr/bin/python3
#
# Randal A. Koene, 20201209
#
# CGI script to call fzupdate.

pagehead = '''Content-type:text/html

<html>
<head>
<link rel="stylesheet" href="/fz.css">
<link rel="stylesheet" href="/fzuistate.css">
<title>fz: Update</title>
</head>
<body>
<script type="module" src="/fzuistate.js"></script>
<style type="text/css">
.map {
    font-family: "Lucida Sans Typewriter";
    font-size: 12px;
    font-style: normal;
    font-variant: normal;
    font-weight: 400;
    //line-height: 17.6px;
    background-color: var(--bgcolor-textarea);
    color: var(--fgcolor-textarea);
}
</style>
'''

print(pagehead)

HELP='''
<h1>fzupdate-cgi API</h1>

<p>
Main modes:
<ul>
<li><code>help=true</code>: This Help page.
<li><code>update=breakeps</code>: Break up an EPS group with a specified target date. (The T_pass option is required for this mode.)
<li><code>update=repeating</code>: Update repeating Nodes.
<li><code>update=variable</code>: Update Nodes with variable or unspecified target dates.
<li><code>update=both</code>: Update both repeating and variable/unspecified target date Nodes.
<li><code>update=passedfixed</code>: Prepare an NNL with passed fixed/exact target date Nodes for conversion.
<li><code>update=convert_passedfixed</code>: Convert Nodes in passed_fixed NNL to variable target date Nodes.
<li><code>update=apply_passedfixed</code>: Apply new target dates chosen for Nodes in the passed_fixed list (posted as <code>td_NODEID</code>
in <code>YYYY-mm-ddTHH:MM</code> format, with the old target date in <code>orig_NODEID</code>) for the Nodes whose <code>apply_NODEID</code>
checkbox is checked, then show the remaining list.
</ul>
</p>

Options:
<ul>
<li><code>T_emulate=YYYYmmddHHMM</code>: Use emulated time instead of actual current time.
<li><code>map_days=NUM</code>: Do updates with a map of size NUM days. Default: 14 days.
<li><code>T_pass=YYYYmmddHHMM</code>: Update up to and including this date. This argument is also used as the specified target date when breaking up an EPS group.
<li><code>full_update=on</code>: Do a complete update of all movable (variable/unspecified) Nodes (passes <code>-T full</code>).
<li><code>ovmultiplier=NUM</code>: Safety margin on computed demand with <code>full_update</code> (passes <code>-m</code>; default 1.1).
<li><code>full_map_days=NUM</code>: Cap the <code>full_update</code> map horizon to NUM days; overflow UTD Nodes are tail-packed beyond the map (passes <code>-F</code>; 0 = uncapped). Overrides the fzupdate config <code>full_map_days_max</code>.
<li><code>verbose=true</code>: Be verbose.
</ul>

<h3>Breaking up an EPS group</h3>

<p>
The Earliest Possible Scheduling (EPS) method keeps groups of Nodes with identical variable target dates together, assuming that they are intended to be treated as a group.
Breaking up an EPS group changes the variable target dates of the Nodes in such a group and converts them to successive target dates, so that
updates will modify and allocate the time needed for the Nodes independently.
</p>

<p>
A link to carry out EPS group breaking is included in the Edit page of each Node.
</p>

<h3>Updating repeating Nodes</h3>

<p>
If passed, the target dates of Nodes that have fixed or exact repeating target dates are updated to their next not-passed occurrence.
</p>

<h3>Updating Nodes with variable or unspecified target dates</h3>

<p>
Target dates are updated to indicate by when these Nodes can be completed by filling available time (not already filled by exact and
fixed target date Nodes) starting at current or emulated time. The order of Nodes with variable or unspecified target dates is not
changed. EPS groups are updated together so that they remain a group with identical target dates.
</p>

<p>
<b>fzupdate/config.json dolater_endofday and doearlier_endofday</b>: These are two reference end-of-day times by which work on variable
target date Nodes should be completed. Which reference time to use in adjusting proposed updated target dates should be determined by
a Node parameter. In the Formalizer 1.x this was based on the 'urgency' parameter, which is now Edge specific, not Node specific.
At present, only the dolater_endofday setting is used. (<b>This is an area of pending improvement, and using a boolean flag tag would
make sense.</b>) These time of day limits are adjusted in accordance with the timezone_offset_hours configuration parameter.
</p>

<p>
<b>fzupdate/config.json timezone_offset_hours</b>: Apply this offset to the update. This is in essence like applying an emulated time that
is the current time plus the offset. This offset is shown and managed through fztimezone.
</p>

<h3>Preparing an NNL with passed fixed/exact target date Nodes for conversion</h3>

<p>
A NNL is filled with Nodes that have non-repeating fixed or exact target dates that have been passed according to the current or
emulated time. This NNL is used for inspection and manual updates as well as automated conversion to variable target dates.
</p>

<p>
A link to call this NNL preparation mode is in the DayWiz page.
</p>

<p>
Each Node in the list has a checkbox (checked by default) and a date&time picker. The picker is preset to a proposed
new target date: the Node's own time of day, today, or tomorrow if that time of day has already passed (according to the
current or emulated time). Change the dates that should be different, uncheck Nodes that should not be updated, then
click <b>Apply</b> once to save the dates of all checked Nodes (mode <code>update=apply_passedfixed</code>). The list
is then made again, so it shows only the Nodes that are still passed.
</p>

'''

# Import modules for CGI handling 
try:
    import cgitb; cgitb.enable()
except:
    pass
import sys, cgi, os, re
sys.stderr = sys.stdout
from time import strftime
import traceback
from io import StringIO
from traceback import print_exc
from subprocess import Popen, PIPE

from fzmodbase import *
from tcpclient import get_server_address
import Graphaccess

Graphaccess.fzmodulebasedir='./' # for use from CGI script

# cgitb.enable()
# cgitb.disable()
# cgitb.enable(display=0, logdir="/tmp/test_python_cgiformget.log")

# Create instance of FieldStorage 
form = cgi.FieldStorage() 

# Get data from fields
#repeating = form.getvalue('repeating')
#variable = form.getvalue('variable')
update = form.getvalue('update')
T_emulate = form.getvalue('T_emulate')
map_days = form.getvalue('map_days')
T_max = form.getvalue('T_max')
full_update = form.getvalue('full_update')
ovmultiplier = form.getvalue('ovmultiplier')
full_map_days = form.getvalue('full_map_days')
btf_days = form.getvalue('btf_days')
verbose = form.getvalue('verbose')
showmaps = form.getvalue('showmaps')
noEOD = form.getvalue('noEOD')
EOD_time = form.getvalue('EOD_time')
T_pass = form.getvalue('T_pass')
showhelp = form.getvalue('help')
dryrun = form.getvalue('dryrun')

# Note: Could add an "update" mode where only the btf_days.txt
#       file is modified without carrying out any Schedule
#       updating. See Log chunk 202506190832.

btf_days_savefile = '/var/www/webdata/formalizer/btf_days.txt'
if btf_days:
    try:
        with open(btf_days_savefile, 'w') as f:
            f.write(btf_days)
    except:
        pass

pagetail = '''<hr>
</body>
</html>
'''

show_passedfixed_steps = """<p>Manually update Nodes that should not be converted (check them, adjust the proposed dates above and click <b>Apply</b>, or use their Edit pages).</p>
<p>To see the list of Nodes in a separate page: <a href="/cgi-bin/fzgraphhtml-cgi.py?srclist=passed_fixed">passed_fixed NNL</a></p>
<p><b>Reload</b> to see how many remain.</p>
<p><a href="/cgi-bin/fzupdate-cgi.py?update=convert_passedfixed">Update the rest</a>.</p>
"""


# def try_command_call(thecmd:str, use_map_style=True)->int:
#     print(f'<!-- thecmd = {thecmd} -->')
#     if use_map_style:
#         print('<div class="map"><pre>')
#     try:
#         p = Popen(thecmd,shell=True,stdin=PIPE,stdout=PIPE,stderr=PIPE,close_fds=True, universal_newlines=True)
#         (child_stdin,child_stdout) = (p.stdin, p.stdout)
#         child_stdin.close()
#         result = child_stdout.read()
#         child_stdout.close()
#         child_stderr.close()
#         print(result)
#         #print(result.replace('\n', '<BR>'))

#     except Exception as ex:                
#         print(ex)
#         f = StringIO()
#         print_exc(file=f)
#         a = f.getvalue().splitlines()
#         for line in a:
#             print(line)

#     if use_map_style:
#         print('</pre></div>')

results = {
    'error': '',
}

def try_command_call(thecmd:str, use_map_style=True)->int:
    global results
    print(f'<!-- thecmd = {thecmd} -->')
    if use_map_style:
        print('<div class="map"><pre>')
    try:
        p = Popen(thecmd,shell=True,stdout=PIPE,stderr=PIPE,close_fds=True, universal_newlines=True)
        child_output, child_error = p.communicate()
        results['error'] = child_error
        exit_code = p.returncode
        print('Output:\n'+child_output)
        print('Error:\n'+child_error)
        print('Exit code: '+str(exit_code))

    except Exception as ex:                
        print(ex)
        f = StringIO()
        print_exc(file=f)
        a = f.getvalue().splitlines()
        for line in a:
            print(line)

    if use_map_style:
        print('</pre></div>')

    return exit_code

def make_filter_passed_fixed():
    completionfilter = 'completion=[0.0-0.999]'
    hoursfilter = 'hours=[0.001-1000.0]'
    if T_emulate:
        targetdatesfilter = f'targetdate=[MIN-{T_emulate}]'
    else:
        targetdatesfilter = 'targetdate=[MIN-NOW]'
    tdpropertiesfilter = 'tdproperty=[fixed-exact]'
    return f'{completionfilter},{hoursfilter},{targetdatesfilter},{tdpropertiesfilter},repeats=false'


def generate_NNL_page():
    # The custom Node line template adds a date&time picker to each Node line.
    thecmd = "./fzgraphhtml -q -e -L 'passed_fixed' -s targetdate -N all -T node=node_pars_in_list_tdedit_template -o STDOUT -E STDOUT"
    try_command_call(thecmd, use_map_style=False)

filterstr = ''
# def get_passed_fixed() ->int:
#     global filterstr
#     config = {}
#     config['verbose'] = True
#     config['logcmdcalls'] = False
#     config['logcmderrors'] = False
#     # Note that Graphaccess uses the subprocess call in fzcmdcalls.py, which does not include a <pre> block.
#     # Add this here if needed:
#     if config['verbose']:
#         print('<div class="map"><pre>')
#     if not Graphaccess.clear_NNL('passed_fixed', config):
#         if config['verbose']:
#             print('</pre></div>')
#         return -1
#     if (filterstr == ''):
#         filterstr = make_filter_passed_fixed()
#     num = Graphaccess.select_to_NNL(filterstr,'passed_fixed')
#     if (num < 0):
#         if config['verbose']:
#             print('</pre></div>')
#         return -2
#     if config['verbose']:
#         print('</pre></div>')
#     return num

def get_passed_fixed() ->int:
    global filterstr
    config = {}
    config['verbose'] = False
    config['logcmdcalls'] = False
    config['logcmderrors'] = False
    # Note that Graphaccess uses the subprocess call in fzcmdcalls.py, which does not include a <pre> block.
    # Add this here if needed:
    if not Graphaccess.clear_NNL('passed_fixed', config):
        print('<div class="map"><pre>')
        print(Graphaccess.results['clearlist'])
        print('</pre></div>')
        return -1
    if (filterstr == ''):
        filterstr = make_filter_passed_fixed()
    print('<div class="map"><pre>')
    num = Graphaccess.select_to_NNL(filterstr,'passed_fixed')
    print('</pre></div>')
    if (num < 0):
        return -2
    return num

tdedit_apply_button = '<p><input type="submit" class="tdedit_apply" value="Apply"> <span class="tdedit_count"></span> <button type="button" class="tiny_button tdedit_all">check all</button> <button type="button" class="tiny_button tdedit_none">uncheck all</button></p>'

# Presets each picker to a proposed new target date (the Node's time of day, today or tomorrow if that time
# has passed), dims unchecked lines and keeps count. Changing a picker checks its line.
# The page fills in TDEDIT_NOW with the current (or emulated) time in YYYYmmddHHMM format.
tdedit_script = """<style>
tr.tdedit_unchecked td { opacity: 0.5; }
</style>
<script>
(function() {
    const t_now = 'TDEDIT_NOW';
    const pickers = Array.from(document.querySelectorAll('input.tdedit_picker'));
    const checks = Array.from(document.querySelectorAll('input.tdedit_check'));
    function pad(n) { return String(n).padStart(2,'0'); }
    function propose(rawtd) {
        if (!/^[0-9]{12}$/.test(rawtd) || !/^[0-9]{12}$/.test(t_now)) return '';
        const hhmm = rawtd.slice(8,12);
        let d = new Date(+t_now.slice(0,4), +t_now.slice(4,6)-1, +t_now.slice(6,8));
        if (hhmm <= t_now.slice(8,12)) d.setDate(d.getDate()+1);
        return d.getFullYear()+'-'+pad(d.getMonth()+1)+'-'+pad(d.getDate())+'T'+hhmm.slice(0,2)+':'+hhmm.slice(2,4);
    }
    function show_count() {
        let n = 0;
        for (const c of checks) {
            c.closest('tr').classList.toggle('tdedit_unchecked', !c.checked);
            if (c.checked) n++;
        }
        const msg = n + ' of ' + checks.length + ' Nodes checked to update.';
        document.querySelectorAll('.tdedit_count').forEach(s => { s.textContent = msg; });
    }
    for (const p of pickers) {
        if (p.name === 'td_') { // not a Node line
            p.closest('td').innerHTML = '';
            continue;
        }
        p.value = propose(p.dataset.rawtd);
        p.addEventListener('change', () => {
            const c = p.closest('tr').querySelector('input.tdedit_check');
            if (c) c.checked = true;
            show_count();
        });
    }
    for (let i = checks.length-1; i >= 0; i--) {
        if (checks[i].name === 'apply_') { // not a Node line
            checks[i].remove();
            checks.splice(i,1);
            continue;
        }
        checks[i].addEventListener('change', show_count);
    }
    document.querySelectorAll('.tdedit_all').forEach(b => b.addEventListener('click', () => { checks.forEach(c => { c.checked = true; }); show_count(); }));
    document.querySelectorAll('.tdedit_none').forEach(b => b.addEventListener('click', () => { checks.forEach(c => { c.checked = false; }); show_count(); }));
    show_count();
})();
</script>
"""

# This is based on the process carred out in fztask.py:update_passed_fixed().
def prepare_convert_passed_fixed():
    get_server_address('.')
    num = get_passed_fixed()
    print(f"<p>Number of passed Fixed or Exact Target Date Nodes: {num}</p>")
    print('<form method="post" action="/cgi-bin/fzupdate-cgi.py">')
    print('<input type="hidden" name="update" value="apply_passedfixed">')
    if T_emulate and re.match(r'^[0-9]{12}$', T_emulate):
        print(f'<input type="hidden" name="T_emulate" value="{T_emulate}">')
    print(tdedit_apply_button)
    print('<table class="blueTable"><tbody>\n')
    generate_NNL_page()
    print('</tbody></table>\n')
    print(tdedit_apply_button)
    print('</form>')
    t_now = T_emulate if (T_emulate and re.match(r'^[0-9]{12}$', T_emulate)) else strftime('%Y%m%d%H%M')
    print(tdedit_script.replace('TDEDIT_NOW', t_now))
    print(show_passedfixed_steps)

node_id_pattern = re.compile(r'^[0-9]{14}\.[0-9]{1,4}$')
datetime_local_pattern = re.compile(r'^([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2})')

def datetime_local_to_YmdHM(dtstr) ->str:
    if not dtstr:
        return ''
    m = datetime_local_pattern.match(dtstr)
    if not m:
        return ''
    return ''.join(m.groups())

def get_chosen_targetdates() ->list:
    changes = []
    for key in form.keys():
        if not key.startswith('td_'):
            continue
        node_id = key[3:]
        if not node_id_pattern.match(node_id):
            continue
        if not form.getvalue('apply_'+node_id): # unchecked
            continue
        newtd = datetime_local_to_YmdHM(form.getvalue(key))
        if not newtd:
            continue
        if newtd == form.getvalue('orig_'+node_id):
            continue
        changes.append( (node_id, newtd) )
    return sorted(changes)

def apply_passed_fixed_dates():
    changes = get_chosen_targetdates()
    if len(changes) == 0:
        print('<p><b>No target dates were changed (no checked Nodes with a new date).</b></p>')
    else:
        num_ok = 0
        print('<table class="blueTable"><tbody>')
        print('<tr><th>Node</th><th>New target date</th><th>Result</th></tr>')
        for node_id, newtd in changes:
            # Arguments are passed as a list (no shell), and both were checked against strict patterns.
            try:
                p = Popen(['./fzedit', '-q', '-E', 'STDOUT', '-M', node_id, '-t', newtd], stdout=PIPE, stderr=PIPE, close_fds=True, universal_newlines=True)
                child_output, child_error = p.communicate()
                exit_code = p.returncode
            except Exception as ex:
                child_output, child_error, exit_code = '', str(ex), -1
            if exit_code == 0:
                num_ok += 1
                result = '<span class="success">updated</span>'
            else:
                result = f'<span class="fail">failed (exit code {exit_code})</span><pre>{child_output}{child_error}</pre>'
            print(f'<tr><td><a href="/cgi-bin/fzgraphhtml-cgi.py?edit={node_id}" target="_blank">{node_id}</a></td><td>{newtd}</td><td>{result}</td></tr>')
        print('</tbody></table>')
        if num_ok == len(changes):
            print(f'<p class="success"><b>Updated the target dates of {num_ok} Nodes.</b></p>')
        else:
            print(f'<p class="fail"><b>Updated the target dates of {num_ok} of {len(changes)} Nodes.</b></p>')
    print('<hr>\n<h3>Remaining passed Fixed or Exact Target Date Nodes</h3>')
    prepare_convert_passed_fixed()

def convert_passed_fixed():
    get_server_address('.')
    num_fixed_converted = Graphaccess.edit_nodes_in_NNL('passed_fixed','tdproperty','variable')
    if (num_fixed_converted > 0):
        print(f'<p><b>Converted {num_fixed_converted} Fixed or Exact Target Date Nodes to Variable Target Date Nodes.</b></p>')

def show_help():
    print(HELP)
    print(pagetail)

if __name__ == '__main__':

    thisscript = os.path.realpath(__file__)
    print(f'<!--(For dev reference, this script is at {thisscript}.) -->')
    print("<!-- [Formalizer: fzupdate handler]\n<p></p> -->")

    if showhelp:
        show_help()
        exit(0)

    #print("<table>")

    add_to_cmd = ''
    if T_emulate:
        add_to_cmd = ' -t '+T_emulate
    if verbose:
        add_to_cmd += ' -V'
    # Let's comment out the following for now to get some feedback
    # else:
    #     add_to_cmd += ' -q'

    thecmd = ''
    if ((update=="breakeps") and T_pass):
        print(f'<p>Breaking EPS group with target date {T_pass}.</p>')
        thecmd = "./fzupdate -E STDOUT -b -T "+T_pass
        try_command_call(thecmd)
        print('<p><b>To see the new target dates assigned, see this <a href="/cgi-bin/fzgraphhtml-cgi.py?num_elements=256&all=on&max_td=202106242138&num_days=&norepeats=on">Schedule of Nodes</a>.</b></p>')

    if ((update=='repeating') or (update=='both')):
        print('<p>Updating repeating Nodes.</p>')
        thecmd = "./fzupdate -E STDOUT -r"+add_to_cmd
        try_command_call(thecmd)
        print('<p><b>To see which Nodes were modified, see the <a href="/cgi-bin/fzgraphhtml-cgi.py?srclist=repeating_updated">repeating_updated</a> Named Node List.</b></p>')

    if ((update=='variable') or (update=='both')):
        if full_update == 'on':
            add_to_cmd += ' -T full'
        else:
            if T_max:
                add_to_cmd += ' -T '+T_max
            else:
                if map_days:
                    add_to_cmd += ' -D '+map_days
        if ovmultiplier:
            add_to_cmd += ' -m '+ovmultiplier
        if full_map_days:
            add_to_cmd += ' -F '+full_map_days
        if btf_days:
            add_to_cmd += ' -B '+btf_days
        if showmaps:
            add_to_cmd += ' -M 30'
        if noEOD:
            add_to_cmd += ' -e'
        if EOD_time:
            add_to_cmd += ' -Z '+EOD_time
        if dryrun == 'on':
            add_to_cmd += ' -d'
        print('<p>Updating variable and unspecified target date Nodes.</p>')
        thecmd = "./fzupdate -E STDOUT -u"+add_to_cmd
        exit_code = try_command_call(thecmd)
        if exit_code != 0:
            print('<p class="fail"><b>The moveables update was not carried out.</b></p>')
            if exit_code == 12:
                print('<p class="fail"><b>Exit code returned bad_config_value.</b></p>')
            print('<p class="fail"><b>Error: '+results['error']+'</b></p>')
        else:
            print('<p class="success"><b>To see which Nodes were modified, see the <a href="/cgi-bin/fzgraphhtml-cgi.py?srclist=batch_updated">batch_updated</a> Named Node List.</b></p>')

    if (update=='passedfixed'):
        prepare_convert_passed_fixed()
        thecmd="passedfixed"
    
    if (update=='convert_passedfixed'):
        convert_passed_fixed()
        thecmd="convert_passedfixed"

    if (update=='apply_passedfixed'):
        apply_passed_fixed_dates()
        thecmd="apply_passedfixed"

    if (len(thecmd)==0):
        print('<p><b>Unrecognized update request.</b></p>')

    print(pagetail)

    sys.exit(0)
