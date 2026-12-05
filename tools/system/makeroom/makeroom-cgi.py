#!/usr/bin/python3
#
# Randal A. Koene, 20261102
#
# Make room in the coming week: a form that proposes skipping repeating Nodes and moving
# VTD Nodes to next week, so that the UTD Nodes on the todo stack can find a place in the
# Schedule. Each proposal is approved or declined in the form, and only approved ones are
# carried out (with fzgraph -C, as the skip button on Node pages does).
#
# Expects GET or POST data of the following forms:
#   (nothing)              show the form for the next 'days' days (see config)
#   days=<n>               show the form for the next n days
#   action=apply           carry out the approved proposals posted by the form
#   help=on                show these options
#
# Which Nodes are proposed is set in makeroom.json (see README.md). Nodes whose skip should
# start out approved, and Nodes never to offer, can also be marked in the form itself; those
# choices are kept in makeroom-prefs.json and added to the lists in makeroom.json.

try:
    import cgitb; cgitb.enable()
except:
    pass
import sys, cgi, os, re, json, html
sys.stderr = sys.stdout
from datetime import datetime, timedelta
from subprocess import run

print("Content-type:text/html\n\n")

webdata_path = "/var/www/webdata/formalizer"
configfile = webdata_path+'/makeroom.json'
historyfile = webdata_path+'/makeroom-history.jsonl'
prefsfile = webdata_path+'/makeroom-prefs.json'  # written by the form (the config file is not)
PREF_LISTS = ('skip_default', 'hide')

DEFAULT_CONFIG = {
    'days': 7,
    'skip_default': [],
    'skip_offer': [],
    'hide': [],
    'list_fixed_repeating': True,
    'list_exact_repeating': False,
    'move_tdprops': ['variable'],
    'move_days': 7,
    'history_weeks': 8,
}

ID_RE = re.compile(r'^\d{14}\.\d+$')
LIST_TEMPLATE = ('node=STRING:@@R@@{{ node_id }}@@F@@{{ rawtd }}@@F@@{{ req_hrs }}'
                 '@@F@@{{ tdprop }}@@F@@{{ topic }}@@F@@{{ excerpt }}\n')
DATES_TEMPLATE = 'node=STRING:@@R@@{{ node_id }}@@F@@{{ rawtd }}\n'
REPEAT_HORIZON_DAYS = 400  # how far ahead to look for the instance a skip lands on

form = cgi.FieldStorage()

interface_options_help = '''
<html>
<head>
<link rel="stylesheet" href="/fz.css">
<link rel="stylesheet" href="/fzuistate.css">
<title>makeroom-cgi API</title>
</head>
<body>
<script type="module" src="/fzuistate.js"></script>

<h1>makeroom-cgi API</h1>

Propose skips of repeating Nodes and moves of VTD Nodes, to make room in the coming week.

<p>
Options:
<ul>
<li><code>days</code>: Number of days to look ahead (default from makeroom.json)
<li><code>action=apply</code>: Carry out the approved proposals (posted by the form)
<li><code>help</code>: This page
</ul>
</p>
<p>Configuration: <code>%s</code></p>

</body>
</html>
''' % configfile

PAGE_HEAD = '''<html>
<head>
<meta charset="utf-8">
<link rel="stylesheet" href="/fz.css">
<link rel="stylesheet" href="/fzuistate.css">
<title>fz: Make Room</title>
<style>
table.mr { border-collapse: collapse; margin-bottom: 1em; }
table.mr th { text-align: left; padding: 4px 8px; border-bottom: 1px solid #888; }
table.mr td { padding: 3px 8px; vertical-align: top; }
table.mr tr.approved td { background: rgba(80, 160, 80, 0.15); }
.muted { opacity: 0.7; }
.note { font-size: 90%%; }
.fail { color: #c33; font-weight: bold; }
.success { color: #393; }
</style>
</head>
<body>
<script type="module" src="/fzuistate.js"></script>
<h1>Make Room: %s</h1>
'''

PAGE_TAIL = '''
<hr>
<p class="note">Configuration: <code>%s</code></p>
<p>[<a href="/index.html">fz: Top</a>]</p>
<script>
function markRow(chkbx) {
    chkbx.closest('tr').classList.toggle('approved', chkbx.checked);
}
document.querySelectorAll('input.approve').forEach(c => { markRow(c); c.addEventListener('change', () => markRow(c)); });
function approveRow(inp) {
    const c = inp.closest('tr').querySelector('input.approve');
    if (c && !c.checked) { c.checked = true; markRow(c); }
}
function updateSkipRow(tr) {
    const n_inp = tr.querySelector('input.skipn');
    const shift = tr.querySelector('input.shift');
    const shifted = shift && shift.value && shift.value !== shift.dataset.orig;
    if (n_inp) n_inp.disabled = shifted;
    const cell = tr.querySelector('td.skipto');
    if (shifted) {
        if (cell) cell.textContent = 'shift instead of skip: later instances follow from the new date';
        return;
    }
    if (!cell || !cell.dataset.to) return;
    const labels = JSON.parse(cell.dataset.to);
    const n = parseInt(n_inp.value, 10);
    cell.textContent = (n >= 1 && n <= labels.length) ? labels[n - 1] : '?';
}
document.querySelectorAll('input.skipn').forEach(i => {
    updateSkipRow(i.closest('tr'));
    i.addEventListener('input', () => { updateSkipRow(i.closest('tr')); approveRow(i); });
});
document.querySelectorAll('input.shift').forEach(i => {
    i.addEventListener('input', () => { updateSkipRow(i.closest('tr')); approveRow(i); });
});
document.querySelectorAll('input.newtd').forEach(i => { i.addEventListener('input', () => approveRow(i)); });
</script>
</body>
</html>
''' % configfile


def load_config() -> tuple:
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(configfile, 'r') as f:
            data = json.load(f)
    except FileNotFoundError:
        return cfg, f'No configuration file at {configfile}, using defaults.'
    except (OSError, ValueError) as e:
        return cfg, f'Could not read {configfile}: {e}. Using defaults.'
    for k, v in data.items():
        if k in cfg:
            cfg[k] = v
    return cfg, ''


def load_prefs() -> tuple:
    """Lists set from the form: {'skip_default': [...], 'hide': [...]}, plus a message on trouble."""
    prefs = {k: [] for k in PREF_LISTS}
    try:
        with open(prefsfile, 'r') as f:
            data = json.load(f)
    except FileNotFoundError:
        return prefs, ''
    except (OSError, ValueError) as e:
        return prefs, f'Could not read {prefsfile}: {e}. Choices made in the form are not in effect.'
    for k in PREF_LISTS:
        if isinstance(data.get(k), list):
            prefs[k] = [x for x in data[k] if isinstance(x, str) and ID_RE.match(x)]
    return prefs, ''


def save_prefs(prefs: dict) -> str:
    """Write the form's lists (via a temporary file, so a failed write leaves the old file). Returns an error or ''."""
    tmp = prefsfile + '.tmp'
    try:
        with open(tmp, 'w') as f:
            json.dump({k: sorted(set(prefs[k])) for k in PREF_LISTS}, f, indent=1)
            f.write('\n')
        os.replace(tmp, prefsfile)
    except OSError as e:
        return f'Could not save {prefsfile}: {e}'
    return ''


def esc(s) -> str:
    return html.escape(str(s), quote=True)


def plain(s: str) -> str:
    """Excerpt text without markup."""
    return ' '.join(html.unescape(re.sub(r'<[^>]+>', '', s)).split())


def td_to_dt(td: str):
    try:
        return datetime.strptime(td, '%Y%m%d%H%M')
    except ValueError:
        return None


def fmt_td(td: str) -> str:
    t = td_to_dt(td)
    return t.strftime('%a %Y-%m-%d %H:%M') if t else td


def schedule_entries(days: int) -> list:
    """Schedule entries of the next 'days' days: one dict per instance, in Schedule order."""
    p = run(['./fzgraphhtml', '-I', '-r', '-N', 'all', '-D', str(days), '-x', '120', '-F', 'txt', '-e',
             '-o', 'STDOUT', '-E', os.devnull, '-q', '-T', LIST_TEMPLATE],
            capture_output=True, text=True, errors='replace')
    if p.returncode != 0:
        raise RuntimeError(f'fzgraphhtml returned {p.returncode}')
    entries = []
    for rec in p.stdout.split('@@R@@')[1:]:
        f = rec.rstrip('\n').split('@@F@@')
        if len(f) < 6 or not ID_RE.match(f[0].strip()):
            continue
        tdprop_raw = f[3]
        # The first instance of a repeating fixed/exact Node carries a skip button, later ones a '*'.
        repeats = ('*' in tdprop_raw) or ('action=skip' in tdprop_raw)
        tdprop = plain(re.sub(r'(?is)<button\b.*?</button>', '', tdprop_raw)).rstrip('*').strip()
        entries.append({'id': f[0].strip(), 'td': f[1].strip(), 'hrs': f[2].strip(), 'tdprop': tdprop,
                        'repeats': repeats, 'topic': f[4].strip(), 'excerpt': plain(f[5])})
    return entries


def repeat_dates(ids: set) -> dict:
    """Upcoming instance dates (YYYYmmddHHMM) of the given repeating Nodes, the current one first.

    These come from the Schedule listing with repeats, which steps through instances the same way
    a skip does (Add_to_Date with the Node's pattern, stopping at the end of a limited span), so
    skipping n instances moves a Node to the date at index n.
    """
    if not ids:
        return {}
    p = run(['./fzgraphhtml', '-I', '-r', '-N', 'all', '-D', str(REPEAT_HORIZON_DAYS), '-F', 'txt', '-e',
             '-o', 'STDOUT', '-E', os.devnull, '-q', '-T', DATES_TEMPLATE],
            capture_output=True, text=True, errors='replace')
    if p.returncode != 0:
        raise RuntimeError(f'fzgraphhtml returned {p.returncode}')
    res = {}
    for rec in p.stdout.split('@@R@@')[1:]:
        f = rec.rstrip('\n').split('@@F@@')
        if len(f) < 2:
            continue
        nid = f[0].strip()
        if nid in ids:
            res.setdefault(nid, []).append(f[1].strip())
    return {k: sorted(set(v)) for k, v in res.items()}


def skip_labels(dates: list, max_n: int, horizon) -> list:
    """Where skipping n = 1..max_n instances lands, as text for the form.

    A skip never goes past the last instance of a limited repeat span (the Node then stops
    repeating). The span is taken to end where the listing stops more than one interval before
    the horizon; otherwise instances past the listing are simply further away than the horizon.
    """
    ts = [td_to_dt(d) for d in dates]
    if not ts or None in ts:
        return ['?'] * max_n
    span_ends = len(ts) >= 2 and ts[-1] + (ts[-1] - ts[-2]) <= horizon

    def label(i: int) -> str:
        return f'{ts[i].strftime("%a %Y-%m-%d %H:%M")} (+{(ts[i] - ts[0]).days} d)'

    labels = []
    for n in range(1, max_n + 1):
        if n < len(ts) - 1 or (n == len(ts) - 1 and not span_ends):
            labels.append(label(n))
        elif span_ends:
            labels.append(label(len(ts) - 1) + ', the last instance: it stops repeating')
        else:
            labels.append(f'after {horizon.strftime("%Y-%m-%d")} (not listed)')
    return labels


def read_history() -> list:
    recs = []
    try:
        with open(historyfile, 'r') as f:
            for line in f:
                try:
                    recs.append(json.loads(line))
                except ValueError:
                    pass
    except OSError:
        pass
    return recs


def skip_weeks(history: list, weeks: int) -> dict:
    """For each Node, in how many of the last 'weeks' weeks it was skipped or shifted with this form."""
    since = datetime.now() - timedelta(weeks=weeks)
    res = {}
    for r in history:
        if r.get('action') not in ('skip', 'shift') or not r.get('ok'):
            continue
        t = td_to_dt(r.get('t', ''))
        if t and t >= since:
            res.setdefault(r['id'], set()).add(t.isocalendar()[:2])
    return {k: len(v) for k, v in res.items()}


def node_link(nid: str, excerpt: str) -> str:
    return f'<a href="/cgi-bin/fzlink.py?id={nid}" target="_blank">{esc(excerpt)}</a>'


def node_age(nid: str) -> str:
    return nid[0:4]


EXPLAIN = '''<details class="note"><summary>How pre-checked and hidden Nodes work</summary>
<ul>
<li><b>default</b> (skip table): tick it to have this Node's skip start out approved every time the form opens,
untick it to stop that. It is saved when you press <i>Carry out approved</i>, even if the skip itself is not approved.</li>
<li><b>hide</b> (both tables): tick it to stop offering this Node here. Hidden Nodes are listed at the bottom of the form,
where <b>unhide</b> brings one back.</li>
<li>These choices are kept in <code>%s</code> and added to the <code>skip_default</code> and <code>hide</code> lists
in <code>%s</code>. Nodes listed in that configuration file show a greyed-out box here: change those in the file.</li>
<li>A dry run shows these changes too, without saving them.</li>
</ul></details>
''' % (prefsfile, configfile)


def pref_box(kind: str, nid: str, in_cfg: bool, in_prefs: bool) -> str:
    """Checkbox for a form choice: greyed out when the configuration file sets it."""
    if in_cfg:
        return (f'<input type="checkbox" checked disabled title="set in {esc(configfile)}">')
    checked = ' checked' if in_prefs else ''
    return f'<input type="checkbox" name="{kind}_{nid}"{checked}>'


def show_form(cfg: dict, days: int, msg: str):
    print(PAGE_HEAD % f'next {days} days')
    prefs, pmsg = load_prefs()
    for m in (msg, pmsg):
        if m:
            print(f'<p class="fail">{esc(m)}</p>')
    try:
        entries = schedule_entries(days)
    except RuntimeError as e:
        print(f'<p class="fail">Could not read the Schedule: {esc(e)}</p>')
        print(PAGE_TAIL)
        return

    cfg_hide, cfg_default = set(cfg['hide']), set(cfg['skip_default'])
    pref_hide, pref_default = set(prefs['hide']), set(prefs['skip_default'])
    hide = cfg_hide | pref_hide
    skip_default, skip_offer = cfg_default | pref_default, set(cfg['skip_offer'])
    move_tdprops = set(cfg['move_tdprops'])
    history = skip_weeks(read_history(), cfg['history_weeks'])

    # One row per Node: repeating Nodes may have several instances in the window.
    skips, moves, seen, hidden_seen = [], [], {}, {}
    for e in entries:
        nid = e['id']
        if nid in hide:
            hidden_seen.setdefault(nid, e)
            continue
        if nid in seen:
            seen[nid]['count'] += 1
            continue
        e['count'] = 1
        seen[nid] = e
        if e['repeats']:
            listed = nid in skip_default or nid in skip_offer
            if (listed or (e['tdprop'] == 'fixed' and cfg['list_fixed_repeating'])
                    or (e['tdprop'] == 'exact' and cfg['list_exact_repeating'])):
                skips.append(e)
        elif e['tdprop'] in move_tdprops:
            moves.append(e)

    dates_msg = ''
    try:
        rdates = repeat_dates({e['id'] for e in skips})
    except RuntimeError as e:
        rdates, dates_msg = {}, f'Could not read later instances, so skip dates are not shown: {e}'
    horizon = datetime.now() + timedelta(days=REPEAT_HORIZON_DAYS)

    print('<form action="/cgi-bin/makeroom-cgi.py" method="post">')
    print('<input type="hidden" name="action" value="apply">')
    print(f'<input type="hidden" name="days" value="{days}">')
    print(EXPLAIN)

    print('<h2>Skip repeating Nodes</h2>')
    print('<p class="note">An approved skip moves the Node to its next regular occurrence '
          '(or further, with a larger number). <b>skip to</b> shows where it would land. '
          'To move the Node to another day instead, change <b>or shift to</b>: that sets its target date, '
          'and all later instances follow from the new date (a weekly Node shifted to Wednesday stays on '
          'Wednesdays). Changing the number or the date approves the row. '
          'Nodes marked <b>default</b> start out approved.</p>')
    if dates_msg:
        print(f'<p class="fail">{esc(dates_msg)}</p>')
    if skips:
        print('<table class="mr"><tr><th>skip</th><th>next</th><th>skip to</th><th>or shift to</th><th>prop</th><th>hrs</th><th>in window</th>'
              '<th>since</th><th>Node</th><th>skipped/shifted recently</th><th>default</th><th>hide</th></tr>')
        for e in skips:
            nid = e['id']
            checked = ' checked' if nid in skip_default else ''
            recent = history.get(nid, 0)
            recent_str = f'{recent} of last {cfg["history_weeks"]} weeks' if recent else ''
            max_n = max(e['count'], 1) + 10
            if nid in rdates:
                labels = skip_labels(rdates[nid], max_n, horizon)
                to_cell = (f'<td class="skipto" data-to="{esc(json.dumps(labels))}">{esc(labels[0])}</td>')
            else:
                to_cell = '<td class="skipto muted">?</td>'
            t = td_to_dt(e['td'])
            cur = t.strftime('%Y-%m-%dT%H:%M') if t else ''
            shift_cell = (f'<td><input type="datetime-local" class="shift" name="shift_{nid}" value="{cur}" data-orig="{cur}">'
                          f'<input type="hidden" name="shiftorig_{nid}" value="{cur}"></td>')
            print(f'<tr><td><input type="hidden" name="shown_{nid}" value="1">'
                  f'<input type="checkbox" class="approve" name="skip_{nid}"{checked}> '
                  f'<input type="number" class="skipn" name="skipn_{nid}" value="1" min="1" max="{max_n}" style="width:3.5em"></td>'
                  f'<td>{esc(fmt_td(e["td"]))}</td>{to_cell}{shift_cell}<td>{esc(e["tdprop"])}</td><td>{esc(e["hrs"])}</td>'
                  f'<td>{e["count"]}&times;</td><td>{node_age(nid)}</td>'
                  f'<td>{node_link(nid, e["excerpt"])} <span class="muted">[{esc(e["topic"])}]</span></td>'
                  f'<td class="note">{esc(recent_str)}</td>'
                  f'<td>{pref_box("default", nid, nid in cfg_default, nid in pref_default)}</td>'
                  f'<td>{pref_box("hide", nid, False, False)}</td></tr>')
        print('</table>')
    else:
        print('<p class="muted">No repeating Nodes to propose.</p>')

    print('<h2>Move VTD Nodes to later</h2>')
    print(f'<p class="note">Proposed: the same weekday and time {cfg["move_days"]} days later. '
          'These start out declined. Changing the date approves the row.</p>')
    if moves:
        print('<table class="mr"><tr><th>move</th><th>now</th><th>to</th><th>hrs</th><th>Node</th><th>hide</th></tr>')
        for e in moves:
            nid = e['id']
            t = td_to_dt(e['td'])
            new = (t + timedelta(days=cfg['move_days'])).strftime('%Y-%m-%dT%H:%M') if t else ''
            print(f'<tr><td><input type="checkbox" class="approve" name="move_{nid}"></td>'
                  f'<td>{esc(fmt_td(e["td"]))}</td>'
                  f'<td><input type="datetime-local" class="newtd" name="newtd_{nid}" value="{new}"></td>'
                  f'<td>{esc(e["hrs"])}</td>'
                  f'<td>{node_link(nid, e["excerpt"])} <span class="muted">[{esc(e["topic"])}]</span></td>'
                  f'<td>{pref_box("hide", nid, False, False)}</td></tr>')
        print('</table>')
    else:
        print('<p class="muted">No VTD Nodes to propose.</p>')

    if hide:
        print('<h2>Hidden Nodes</h2>')
        print('<p class="note">Never offered above. Those with a box can be brought back with <b>unhide</b>; '
              'the others are hidden in the configuration file. Nodes not in the Schedule window show only their ID.</p>')
        print('<table class="mr"><tr><th>unhide</th><th>Node</th></tr>')
        for nid in sorted(hide):
            e = hidden_seen.get(nid)
            label = (f'{node_link(nid, e["excerpt"])} <span class="muted">[{esc(e["topic"])}]</span>' if e
                     else f'<a href="/cgi-bin/fzlink.py?id={nid}" target="_blank">{nid}</a>')
            box = ('<span class="muted" title="set in the configuration file">config</span>' if nid in cfg_hide
                   else f'<input type="checkbox" name="unhide_{nid}">')
            print(f'<tr><td>{box}</td><td>{label}</td></tr>')
        print('</table>')
    print('<p><label><input type="checkbox" name="dryrun"> Dry run (show the commands, change nothing)</label> '
          '<input type="submit" value="Carry out approved"></p>')
    print('</form>')
    print(PAGE_TAIL)


def apply_pref_choices(cfg: dict, dryrun: bool, now: str) -> int:
    """Save default/hide choices posted by the form and show them. Returns the number of changes."""
    prefs, pmsg = load_prefs()
    if pmsg:
        print(f'<p class="fail">{esc(pmsg)} Choices were not saved.</p>')
        return 0
    cfg_default, cfg_hide = set(cfg['skip_default']), set(cfg['hide'])
    default, hide = set(prefs['skip_default']), set(prefs['hide'])
    changes = []
    for key in form.keys():
        m = re.fullmatch(r'(shown|hide|unhide)_(\d{14}\.\d+)', key)
        if not m:
            continue
        kind, nid = m.groups()
        if kind == 'shown':  # a skip row: its default box is either ticked or not
            want = bool(form.getvalue(f'default_{nid}')) or nid in cfg_default
            if want and nid not in default and nid not in cfg_default:
                default.add(nid); changes.append((nid, 'default on'))
            elif not want and nid in default:
                default.discard(nid); changes.append((nid, 'default off'))
        elif kind == 'hide' and nid not in hide and nid not in cfg_hide:
            hide.add(nid); changes.append((nid, 'hidden'))
        elif kind == 'unhide' and nid in hide:
            hide.discard(nid); changes.append((nid, 'unhidden'))
    if not changes:
        return 0
    err = '' if dryrun else save_prefs({'skip_default': list(default), 'hide': list(hide)})
    print('<h2>Form choices</h2>')
    print('<table class="mr"><tr><th>Node</th><th>change</th><th>result</th></tr>')
    for nid, what in changes:
        link = f'<a href="/cgi-bin/fzlink.py?id={nid}" target="_blank">{nid}</a>'
        result = ('<span class="muted">dry run</span>' if dryrun else
                  (f'<span class="fail">{esc(err)}</span>' if err else '<span class="success">saved</span>'))
        print(f'<tr><td>{link}</td><td>{esc(what)}</td><td>{result}</td></tr>')
        if not dryrun:
            try:
                with open(historyfile, 'a') as f:
                    f.write(json.dumps({'t': now, 'id': nid, 'action': 'pref', 'value': what, 'ok': not err}) + '\n')
            except OSError:
                pass
    print('</table>')
    return len(changes)


def apply_choices(cfg: dict, days: int):
    print(PAGE_HEAD % 'results')
    dryrun = bool(form.getvalue('dryrun'))
    actions = []
    for key in form.keys():
        m = re.fullmatch(r'(skip|move)_(\d{14}\.\d+)', key)
        if not m:
            continue
        kind, nid = m.groups()
        shift_val = form.getvalue(f'shift_{nid}', '')
        if kind == 'skip' and shift_val and shift_val != form.getvalue(f'shiftorig_{nid}', ''):
            try:
                td = datetime.strptime(shift_val, '%Y-%m-%dT%H:%M').strftime('%Y%m%d%H%M')
            except ValueError:
                actions.append(('shift', nid, '', f'invalid new target date for {nid}: {shift_val}'))
                continue
            actions.append(('shift', nid, td, ''))
        elif kind == 'skip':
            try:
                n = int(form.getvalue(f'skipn_{nid}', '1'))
            except ValueError:
                n = 0
            if n < 1:
                actions.append((kind, nid, '', f'invalid skip number for {nid}'))
                continue
            actions.append((kind, nid, str(n), ''))
        else:
            val = form.getvalue(f'newtd_{nid}', '')
            try:
                td = datetime.strptime(val, '%Y-%m-%dT%H:%M').strftime('%Y%m%d%H%M')
            except ValueError:
                actions.append((kind, nid, '', f'invalid new target date for {nid}: {val}'))
                continue
            actions.append((kind, nid, td, ''))

    now = datetime.now().strftime('%Y%m%d%H%M')
    pref_changes = apply_pref_choices(cfg, dryrun, now)
    if not actions and not pref_changes:
        print('<p>Nothing was approved.</p>')
    print('<table class="mr"><tr><th>Node</th><th>action</th><th>result</th></tr>')
    for kind, nid, val, err in actions:
        if kind == 'skip':
            what = f'skip {val}'
        else:
            what = (f'{kind} to {fmt_td(val)}' if val else kind)
        link = f'<a href="/cgi-bin/fzlink.py?id={nid}" target="_blank">{nid}</a>'
        if err:
            print(f'<tr><td>{link}</td><td>{esc(what)}</td><td class="fail">{esc(err)}</td></tr>')
            continue
        # A shift sets the target date of a repeating Node, as a move does for a VTD Node.
        api = f'/fz/graph/nodes/{nid}?skip={val}' if kind == 'skip' else f'/fz/graph/nodes/{nid}?targetdate={val}'
        cmd = ['./fzgraph', '-E', 'STDOUT', '-C', api]
        if dryrun:
            print(f'<tr><td>{link}</td><td>{esc(what)}</td><td><code>{esc(" ".join(cmd))}</code></td></tr>')
            continue
        p = run(cmd, capture_output=True, text=True, errors='replace')
        ok = p.returncode == 0
        out = (p.stdout + p.stderr).strip()
        result = '<span class="success">done</span>' if ok else f'<span class="fail">error {p.returncode}</span> {esc(out[-300:])}'
        print(f'<tr><td>{link}</td><td>{esc(what)}</td><td>{result}</td></tr>')
        try:
            with open(historyfile, 'a') as f:
                f.write(json.dumps({'t': now, 'id': nid, 'action': kind, 'value': val, 'ok': ok}) + '\n')
        except OSError as e:
            print(f'<tr><td colspan="3" class="fail">Could not record in {esc(historyfile)}: {esc(e)}</td></tr>')
    print('</table>')
    if dryrun:
        print('<p>Dry run: nothing was changed.</p>')
    print(f'<p>[<a href="/cgi-bin/makeroom-cgi.py?days={days}">Back to the form</a>] '
          '[<a href="/cgi-bin/schedule-cgi.py?c=true&num_days=7&s=20" target="_blank">Schedule</a>]</p>')
    print(PAGE_TAIL)


if __name__ == '__main__':
    if form.getvalue('help'):
        print(interface_options_help)
        sys.exit(0)
    cfg, msg = load_config()
    try:
        days = int(form.getvalue('days', cfg['days']))
    except ValueError:
        days = cfg['days']
    days = max(1, min(days, 31))
    if form.getvalue('action') == 'apply':
        apply_choices(cfg, days)
    else:
        show_form(cfg, days, msg)
    sys.exit(0)
