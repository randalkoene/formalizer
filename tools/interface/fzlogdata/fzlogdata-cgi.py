#!/usr/bin/python3
#
# Randal A. Koene, 20240418
#
# This CGI handler provides a near-verbatim equivalent access to fzlogdata via web form.

# Import modules for CGI handling 
try:
    import cgitb; cgitb.enable()
except:
    pass
import sys, cgi, os, json, re, secrets
sys.stderr = sys.stdout
from time import strftime
from datetime import datetime
import traceback
from io import StringIO
from traceback import print_exc
from subprocess import Popen, PIPE

config = {
    'verbose': False,
    'logcmdcalls': False,
    'cmdlog': '/var/www/webdata/formalizer/fzlogdata-cgi.log',
    # Interpretive notes shown on the Log Timeline page (added and edited there).
    'timeline_notes': '/var/www/webdata/formalizer/log_timeline_notes.json',
}

results = {}

def print_html_header():
    print("Content-type:text/html\n\n")

def try_subprocess_check_output(thecmdstring, resstore):
    if config['verbose']:
        print(f'Calling subprocess: `{thecmdstring}`', flush=True)
        print('<pre>')
    if config['logcmdcalls']:
        with open(config['cmdlog'],'a') as f:
            f.write(thecmdstring+'\n')
    try:
        p = Popen(thecmdstring,shell=True,stdin=PIPE,stdout=PIPE,close_fds=True, universal_newlines=True)
        (child_stdin,child_stdout) = (p.stdin, p.stdout)
        child_stdin.close()
        result = child_stdout.read()
        if resstore:
            results[resstore] = result
        child_stdout.close()
        if result and config['verbose']:
            print(result)
            print('</pre>')
        return 0

    except Exception as ex:
        print('<pre>')
        print(ex)
        f = StringIO()
        print_exc(file=f)
        a = f.getvalue().splitlines()
        for line in a:
            print(line)
        print('</pre>')
        return 1

def show_full_Log_data():
    print_html_header()
    thecmd = './fzlogdata -q -E STDOUT -d formalizer -s randalk -I -F html -o STDOUT'
    res = try_subprocess_check_output(thecmd, resstore='logdata_html')
    #print('<html><body>res = %s</body></html>' % str(res))
    if res!=0:
        print('Call to fzlogdata failed.')
        sys.exit(1)
    if 'logdata_html' not in results:
        print('Missing logdata_html result.')
        sys.exit(1)
    if isinstance(results['logdata_html'], str):
        print(results['logdata_html'])
    else:
        try:
            print(results['logdata_html'].decode())
        except Exception as e:
            print('Exception: '+str(e))
            sys.exit(1)

def show_Log_timeline():
    print_html_header()
    thecmd = './fzlogdata -q -E STDOUT -d formalizer -s randalk -T -F html -o STDOUT'
    res = try_subprocess_check_output(thecmd, resstore='timeline_html')
    if res!=0 or 'timeline_html' not in results or not results['timeline_html']:
        print('<html><body>Call to fzlogdata for the Log timeline failed.</body></html>')
        sys.exit(1)
    print(results['timeline_html'])

# ---- Log Timeline notes ----
#
# The notes file holds {"notes": [{"id", "from", "to", "text"}, ...]}, where
# "from" and "to" are YYYYmmdd dates ("to" may be "" for a single day).

MAX_NOTE_CHARS = 4000

def load_timeline_notes()->list:
    try:
        with open(config['timeline_notes'], 'r') as f:
            data = json.load(f)
        notes = data.get('notes', []) if isinstance(data, dict) else []
        return [n for n in notes if isinstance(n, dict)]
    except FileNotFoundError:
        return []

def save_timeline_notes(notes:list):
    notes.sort(key=lambda n: (n.get('from', ''), n.get('to', ''), n.get('id', '')))
    tmpfile = config['timeline_notes'] + '.tmp'
    with open(tmpfile, 'w') as f:
        json.dump({'notes': notes}, f, indent=1)
    os.replace(tmpfile, config['timeline_notes'])

def valid_ymd(s:str)->bool:
    if not re.fullmatch(r'[0-9]{8}', s):
        return False
    try:
        datetime.strptime(s, '%Y%m%d')
        return True
    except ValueError:
        return False

def json_response(data:dict):
    print("Content-type:application/json\n")
    print(json.dumps(data))

def timeline_notes_request(action:str, form):
    try:
        if action == 'get':
            json_response({'ok': True, 'notes': load_timeline_notes()})
            return
        if os.environ.get('REQUEST_METHOD', 'GET') != 'POST':
            json_response({'ok': False, 'error': 'Changing notes requires POST.'})
            return
        notes = load_timeline_notes()
        note_id = (form.getvalue('id') or '').strip()
        if action == 'delete':
            remaining = [n for n in notes if n.get('id') != note_id]
            if len(remaining) == len(notes):
                json_response({'ok': False, 'error': 'No note with that id.'})
                return
            save_timeline_notes(remaining)
            json_response({'ok': True, 'notes': remaining})
            return
        if action == 'save':
            t_from = (form.getvalue('from') or '').strip()
            t_to = (form.getvalue('to') or '').strip()
            text = (form.getvalue('text') or '').strip()
            if not valid_ymd(t_from):
                json_response({'ok': False, 'error': 'The From date must be a valid YYYYmmdd date.'})
                return
            if t_to and not valid_ymd(t_to):
                json_response({'ok': False, 'error': 'The To date must be a valid YYYYmmdd date, or empty.'})
                return
            if t_to and t_to < t_from:
                t_from, t_to = t_to, t_from
            if t_to == t_from:
                t_to = ''
            if not text:
                json_response({'ok': False, 'error': 'The note text is empty.'})
                return
            if len(text) > MAX_NOTE_CHARS:
                json_response({'ok': False, 'error': 'The note text is longer than %d characters.' % MAX_NOTE_CHARS})
                return
            note = {'id': note_id, 'from': t_from, 'to': t_to, 'text': text}
            if note_id:
                for i, n in enumerate(notes):
                    if n.get('id') == note_id:
                        notes[i] = note
                        break
                else:
                    json_response({'ok': False, 'error': 'No note with that id.'})
                    return
            else:
                note['id'] = datetime.now().strftime('%Y%m%d%H%M%S') + '-' + secrets.token_hex(3)
                notes.append(note)
            save_timeline_notes(notes)
            json_response({'ok': True, 'notes': notes})
            return
        json_response({'ok': False, 'error': 'Unknown timeline_notes action.'})
    except Exception as e:
        json_response({'ok': False, 'error': 'Server error: ' + str(e)})

if __name__ == '__main__':
    form = cgi.FieldStorage()
    full = form.getvalue("full")
    summary = form.getvalue("summary")
    timeline = form.getvalue("timeline")
    timeline_notes = form.getvalue("timeline_notes")

    if timeline_notes:
        timeline_notes_request(timeline_notes, form)
    elif full:
        show_full_Log_data()
    elif timeline:
        show_Log_timeline()
    else:
        print_html_header()

    sys.exit(0)
