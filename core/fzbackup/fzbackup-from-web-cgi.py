#!/usr/bin/python3
#
# fzbackup-from-web-cgi.py
#
# Randal A. Koene, 20231225 (progress page 20261128)
#
# The web backup page, used by the backup buttons in DayWiz and on the
# Milestones page. It asks fzserverpq to run fzbackup-mirror-to-github.sh as
# the Formalizer user in the background (CGIbg_run_as_user), and then shows the
# backup's progress live: the page polls the output file in /formalizer/data/
# every second, ticks off the steps, shows the elapsed time and ends with a
# clear OK, FAILED, STOPPED or SIGNIN EXPIRED. There is no time limit. The
# backup first checks the Google Drive sign-in of the off-site copy; if it has
# expired, nothing is done and the page explains how to renew it
# (fzbackup-renew-gdrive.sh in a terminal) and offers to run the backup again. When no new output has
# appeared for 2 minutes, the page says so and offers to stop the backup
# (fzbackup-stop.sh, also run through fzserverpq).
#
# Modes:
#   (none)         start a backup (or show the one already running) and its progress
#   action=watch   show the progress of the running or last backup, start nothing
#   action=status  JSON: is the backup running ({"running": bool, "pid": .., "started": ..})
#   action=stop    stop the running backup (JSON answer)
#
# NOTE: For this to work, the user running fzserverpq must be a member of the
#       www-data group, /var/www/webdata/formalizer must be writable by that
#       group, and fzbackup-mirror-to-github.sh and fzbackup-stop.sh must be in
#       predefined_CGIbg in the fzserverpq configuration.

import sys, cgi, os, json, html
from time import sleep, strftime, time

try:
    import cgitb; cgitb.enable()
except:
    pass

webdata_path = "/var/www/webdata/formalizer"
outfile = webdata_path + '/fzbackup-mirror-to-github.out'
outfile_url = '/formalizer/data/fzbackup-mirror-to-github.out'
signalfile = webdata_path + '/fzbackup-mirror-to-github.signal'
pidfile = webdata_path + '/fzbackup-web.pid'
stopoutfile = webdata_path + '/fzbackup-stop.out'

form = cgi.FieldStorage()
action = form.getvalue('action')


def running_backup():
    """(pid, started 'YYYYmmddHHMMSS') of the running web backup, or (None, None)."""
    try:
        with open(pidfile) as f:
            parts = f.read().split()
        pid = int(parts[0])
        with open(f'/proc/{pid}/cmdline', 'rb') as f:
            if b'fzbackup-mirror-to-github' not in f.read():
                return (None, None)
        return (pid, parts[1] if len(parts) > 1 else '')
    except (OSError, ValueError, IndexError):
        return (None, None)


def fz_request(request: str) -> str:
    """An FZ API request to fzserverpq; returns '' on success, else the problem."""
    try:
        from tcpclient import serial_API_request
        serial_API_request(request, running_on_server=True, error_exit_pause=False)
        return ''
    except SystemExit:
        return 'fzserverpq refused or did not answer the request (is it running?)'
    except Exception as e:
        return str(e)


def answer_json(data: dict):
    print("Content-type:application/json\n")
    print(json.dumps(data))


def start_backup() -> str:
    """Start the backup; wait until it has written its PID file. Returns '' or the problem."""
    t_start = strftime('%Y%m%d%H%M%S')
    problem = fz_request(f'CGIbg_run_as_user(fzbackup-mirror-to-github.sh,S={signalfile},{outfile})')
    if problem:
        return problem
    for i in range(15):
        sleep(1)
        pid, started = running_backup()
        if pid and started >= t_start:
            return ''
    return ('the backup did not start within 15 seconds. Check that fzserverpq is running and that '
            'fzbackup-mirror-to-github.sh is in predefined_CGIbg in its configuration.')


PAGE = '''Content-type:text/html

<html>
<head>
<link rel="icon" href="/favicon-nodes-32x32.png">
<link rel="stylesheet" href="/fz.css">
<link rel="stylesheet" href="/fzuistate.css">
<title>FZ: Backup</title>
<style>
#steps li { margin: 2px 0; }
.step-todo { color: grey; }
.step-now { font-weight: bold; }
.step-done::before { content: "\\2713  "; color: green; }
.step-failed::before { content: "\\2717  "; color: red; }
.step-now::before { content: "\\25B6  "; }
.result-ok { background-color: #2e7d32; color: white; padding: 6px 10px; }
.result-failed { background-color: #c62828; color: white; padding: 6px 10px; }
.result-stopped { background-color: #ef6c00; color: white; padding: 6px 10px; }
#stall { display: none; border: 2px solid #ef6c00; padding: 8px; margin: 8px 0; }
#renew { display: none; border: 2px solid #c62828; padding: 8px; margin: 8px 0; }
#signinwarn { display: none; border: 2px solid #ef6c00; padding: 8px; margin: 8px 0; }
#rerun { display: none; }
pre.out { background-color: var(--bgcolor-textarea); color: var(--fgcolor-textarea); padding: 6px; max-height: 60vh; overflow: auto; }
</style>
</head>
<body>
<script type="module" src="/fzuistate.js"></script>
<h2>Formalizer backup</h2>
%s
<p id="status">Waiting for the backup's output... <span id="elapsed"></span></p>
<div id="renew">
<b>The Google Drive sign-in for the off-site copy has expired.</b> Google ends it after 7 days
while the Google app of the off-site backup is not published yet.
<ol>
<li>In a terminal, run <code>fzbackup-renew-gdrive.sh</code>. It shows how to answer rclone's three
questions, opens a browser to sign in, and then makes the off-site copy.</li>
<li>Then run the whole backup again:
<button type="button" class="button button2" onclick="runAgain();">Run the backup again</button></li>
</ol>
</div>
<div id="signinwarn"></div>
<ol id="steps">
<li class="step-todo">Daily operations (at most once per day)</li>
<li class="step-todo">Fresh database backup</li>
<li class="step-todo">Commit and push ~/.formalizer to GitHub</li>
<li class="step-todo">Encrypted off-site copy (restic)</li>
<li class="step-todo">Summary</li>
</ol>
<div id="stall">
<b>No new output for <span id="stallmins"></span>.</b> The step in progress is <b id="stallstep"></b>.
The backup may just be slow (e.g. Google Drive), or it may be stuck
(e.g. waiting for a password, or an expired Google sign-in).
<button type="button" class="button button2" onclick="keepWaiting();">Keep waiting</button>
<button type="button" class="button button1" onclick="stopBackup();">Stop backup</button>
</div>
<p><button type="button" id="stopbtn" class="button button2" onclick="stopBackup();">Stop backup</button></p>
<p id="rerun"><button type="button" class="button button2" onclick="runAgain();">Run the backup again</button></p>
<pre id="out" class="out"></pre>
<details id="listsbox" style="display:none;"><summary>Lists of backup files</summary><pre id="lists" class="out"></pre></details>
<p>[<a href="/cgi-bin/fzbackup-cgi.py?action=show" target="_blank">Backups page</a>]
[<a href="/cgi-bin/fzbackup-from-web-cgi.py?action=watch">watch the last backup again</a>]</p>
<script>
const STALL_MS = 2*60*1000;
const startedMs = %d;
let lastText = '', lastChangeMs = Date.now(), stallDismissedAt = 0, finished = false, notRunningCount = 0;

function el(id) { return document.getElementById(id); }
function fmtElapsed(ms) { const s = Math.floor(ms/1000); return Math.floor(s/60) + ' min ' + (s%%60) + ' s'; }

function render(text) {
  const listAt = text.indexOf('List of Database backup files:');
  const resultAt = text.lastIndexOf('RESULT:');
  let main = text, lists = '';
  if (listAt >= 0) {
    main = text.substring(0, listAt) + (resultAt > listAt ? text.substring(resultAt) : '');
    lists = text.substring(listAt, resultAt > listAt ? resultAt : text.length);
  }
  el('out').textContent = main;
  if (lists) { el('lists').textContent = lists; el('listsbox').style.display = 'block'; }
  // Steps: the latest "=== STEP n/5" is in progress, the ones before are done.
  const items = el('steps').children;
  const stepNums = [...text.matchAll(/^=== STEP (\\d+)\\//gm)].map(m => parseInt(m[1]));
  const current = stepNums.length ? stepNums[stepNums.length-1] : 0;
  const failedSteps = [...text.matchAll(/^FAILED: step (\\d+)/gm)].map(m => parseInt(m[1]));
  for (let i = 0; i < items.length; i++) {
    const n = i+1;
    let cls = 'step-todo';
    if (n < current || (finished && n === current && !/STOPPED/.test(text))) cls = 'step-done';
    if (n === current && !finished) cls = 'step-now';
    if (failedSteps.includes(n)) cls = 'step-failed';
    items[i].className = cls;
  }
  return current ? items[current-1].textContent : '';
}

// The sentence fzbackup-offsite.py prints when the Google sign-in has expired.
const SIGNIN_EXPIRED = 'The Google Drive sign-in has expired.';

function showSigninNotices(text) {
  const w = text.match(/^WARNING: the Google Drive sign-in.*$/m);
  if (w) { el('signinwarn').textContent = w[0]; el('signinwarn').style.display = 'block'; }
  if (text.includes(SIGNIN_EXPIRED)) el('renew').style.display = 'block';
}

function showResult(text) {
  const m = text.match(/^RESULT: (OK|FAILED|STOPPED|SIGNIN EXPIRED)(.*)$/m);
  if (!m) return false;
  finished = true;
  const cls = {OK: 'result-ok', FAILED: 'result-failed', STOPPED: 'result-stopped', 'SIGNIN EXPIRED': 'result-failed'}[m[1]];
  const msg = {OK: 'Backup done.', FAILED: 'Backup finished with a problem: see the FAILED lines below.', STOPPED: 'Backup stopped.',
               'SIGNIN EXPIRED': 'Nothing was backed up: the Google Drive sign-in has expired. See below how to renew it.'}[m[1]];
  const detail = m[1] === 'SIGNIN EXPIRED' ? '' : ' (' + m[1] + m[2] + ')';
  el('status').innerHTML = '<span class="' + cls + '">' + msg + detail + '</span> ' + el('elapsed').outerHTML;
  el('stall').style.display = 'none';
  el('stopbtn').style.display = 'none';
  // The renewal box has its own button to run the backup again.
  if (m[1] !== 'OK' && el('renew').style.display !== 'block') el('rerun').style.display = 'block';
  return true;
}

function runAgain() { window.location.href = '/cgi-bin/fzbackup-from-web-cgi.py?t=' + Date.now(); }

async function poll() {
  if (finished) return;
  try {
    const r = await fetch('%s?t=' + Date.now(), {cache: 'no-store'});
    if (r.ok) {
      const text = await r.text();
      if (text !== lastText) { lastText = text; lastChangeMs = Date.now(); }
      // Only show output of this run (the file still holds the previous run's until it starts).
      if (text.startsWith('Formalizer backup started') || text.includes('=== STEP')) {
        const stepName = render(text) || 'checking the off-site sign-in';
        showSigninNotices(text);
        if (showResult(text)) { render(text); return; }
        el('status').firstChild.textContent = 'Backup running: ' + stepName + '. ';
        const quietMs = Date.now() - lastChangeMs;
        if (quietMs > STALL_MS && lastChangeMs > stallDismissedAt) {
          el('stallmins').textContent = fmtElapsed(quietMs);
          el('stallstep').textContent = stepName;
          el('stall').style.display = 'block';
        } else {
          el('stall').style.display = 'none';
        }
      }
    }
  } catch (e) { console.error(e); }
  el('elapsed').textContent = '(' + fmtElapsed(Date.now() - startedMs) + ')';
}

async function checkRunning() {
  if (finished) return;
  try {
    const r = await fetch('/cgi-bin/fzbackup-from-web-cgi.py?action=status&t=' + Date.now(), {cache: 'no-store'});
    const s = await r.json();
    notRunningCount = s.running ? 0 : notRunningCount + 1;
    if (notRunningCount >= 3) {
      await poll();
      if (!finished) {
        finished = true;
        el('status').innerHTML = '<span class="result-failed">The backup is no longer running, but it did not report a result. It may have crashed or been killed; see the output below.</span>';
        el('stall').style.display = 'none';
        el('stopbtn').style.display = 'none';
      }
    }
  } catch (e) { console.error(e); }
}

function keepWaiting() { stallDismissedAt = Date.now(); lastChangeMs = Date.now(); el('stall').style.display = 'none'; }

async function stopBackup() {
  if (!confirm('Stop the running backup? Steps already done stay done; the step in progress is interrupted.')) return;
  el('stopbtn').disabled = true;
  try {
    const r = await fetch('/cgi-bin/fzbackup-from-web-cgi.py?action=stop', {method: 'POST', cache: 'no-store'});
    const s = await r.json();
    if (s.problem) alert('Could not stop the backup: ' + s.problem);
  } catch (e) { alert('Could not stop the backup: ' + e); }
}

poll();
setInterval(poll, 1000);
setInterval(checkRunning, 3000);
</script>
</body>
</html>
'''


def show_progress_page(note: str, started_ms: int):
    print(PAGE % (note, started_ms, outfile_url))


def started_ms_of(started: str) -> int:
    try:
        from datetime import datetime
        return int(datetime.strptime(started, '%Y%m%d%H%M%S').timestamp() * 1000)
    except (ValueError, TypeError):
        return int(time() * 1000)


if __name__ == '__main__':
    if action == 'status':
        pid, started = running_backup()
        answer_json({'running': pid is not None, 'pid': pid, 'started': started})
        sys.exit(0)

    if action == 'stop':
        pid, started = running_backup()
        if pid is None:
            answer_json({'problem': 'no backup is running'})
        else:
            answer_json({'problem': fz_request(f'CGIbg_run_as_user(fzbackup-stop.sh,,{stopoutfile})')})
        sys.exit(0)

    pid, started = running_backup()
    if action == 'watch' or pid is not None:
        note = ('<p>A backup is already running (started ' + html.escape(started) + '); showing its progress.</p>'
                if pid is not None and action != 'watch' else '')
        show_progress_page(note, started_ms_of(started) if pid is not None else int(time() * 1000))
        sys.exit(0)

    problem = start_backup()
    if problem:
        print("Content-type:text/html\n")
        print('<html><head><link rel="stylesheet" href="/fz.css"><title>FZ: Backup</title></head><body>')
        print('<h2>Formalizer backup</h2><p><b>The backup could not be started:</b> ' + html.escape(problem) + '</p>')
        print('</body></html>')
        sys.exit(0)

    pid, started = running_backup()
    show_progress_page('', started_ms_of(started))
