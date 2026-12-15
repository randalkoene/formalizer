#!/usr/bin/env python3
"""invoicing - Invoices for work logged in the Formalizer, and a ledger of the intervals invoiced.

One accounting session = one Log interval = one invoice. For a session, the tool lists the Log
chunks of the client's Boolean Tag Flag category (e.g. WORK) through fzclaude, groups them by
Node, and keeps a decision (yes, no, mixed) for each Node in nodes.tsv. Chunks of mixed Nodes
are decided one by one in chunks.tsv. The report is the text of the accounting section (selected
chunk IDs, minutes per day, totals) in the format of the accounting document, plus the amount.

All data (configuration, ledger, session files) is kept outside the repository, in
$INVOICING_DIR (default: ~/.formalizer/invoicing). See README.md for the whole process.
"""

import argparse
import base64
import datetime
import html
import json
import os
import re
import shutil
import subprocess
import sys

DATA_DIR = os.environ.get('INVOICING_DIR') or os.path.join(os.path.expanduser('~'), '.formalizer', 'invoicing')
CONFIG_PATH = os.path.join(DATA_DIR, 'config.json')
LEDGER_PATH = os.path.join(DATA_DIR, 'ledger.json')
DECISIONS = ('yes', 'no', 'mixed', '?')
CHUNK_DECISIONS = ('yes', 'no', '?')
STATUSES = ('draft', 'reported', 'sent', 'paid')
CHUNK_LINE = re.compile(r'^(\d{12})\s+(\d+|\?)\s+(\S+)\s+(\S+)\s+(.*)$')


def fail(msg: str):
    print(f'invoicing: {msg}', file=sys.stderr)
    sys.exit(1)


def read_json(path: str, default):
    if not os.path.exists(path):
        return default
    with open(path) as f:
        return json.load(f)


def write_json(path: str, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(data, f, indent=2)
        f.write('\n')
    os.replace(tmp, path)


def stamp_ok(s: str) -> bool:
    try:
        datetime.datetime.strptime(s, '%Y%m%d%H%M')
        return True
    except (TypeError, ValueError):
        return False


def fmt_stamp(s: str) -> str:
    return f'{s[:4]}-{s[4:6]}-{s[6:8]} {s[8:10]}:{s[10:12]}'


# ------------------------------------------------------------------ configuration and ledger

def load_config() -> dict:
    return read_json(CONFIG_PATH, {'clients': {}})


def client_cfg(cfg: dict, client: str) -> dict:
    if client not in cfg['clients']:
        fail(f'no client "{client}" (add it with: invoicing.py client {client} --name ... --rate ...)')
    return cfg['clients'][client]


def load_ledger() -> dict:
    return read_json(LEDGER_PATH, {'sessions': []})


def client_sessions(ledger: dict, client: str) -> list:
    return sorted((s for s in ledger['sessions'] if s['client'] == client), key=lambda s: s['session'])


def find_session(ledger: dict, client: str, n=None) -> dict:
    ss = client_sessions(ledger, client)
    if not ss:
        fail(f'no sessions for {client}')
    if n is None:
        return ss[-1]
    for s in ss:
        if s['session'] == n:
            return s
    fail(f'no session #{n} for {client}')


def session_dir(client: str, n: int) -> str:
    return os.path.join(DATA_DIR, client, f'session-{n:02d}')


# ------------------------------------------------------------------ TSV files

def read_tsv(path: str) -> list:
    rows = []
    with open(path) as f:
        header = f.readline().rstrip('\n').split('\t')
        for line in f:
            line = line.rstrip('\n')
            if not line.strip():
                continue
            vals = line.split('\t')
            vals += [''] * (len(header) - len(vals))
            rows.append(dict(zip(header, vals)))
    return rows


def write_tsv(path: str, header: list, rows: list):
    with open(path, 'w') as f:
        f.write('\t'.join(header) + '\n')
        for r in rows:
            f.write('\t'.join(str(r.get(h, '')).replace('\t', ' ') for h in header) + '\n')


NODE_COLS = ['decision', 'source', 'node', 'chunks', 'minutes', 'description', 'note']
CHUNK_COLS = ['decision', 'chunk', 'minutes', 'node', 'description']
MIXED_COLS = CHUNK_COLS + ['source', 'note']


# ------------------------------------------------------------------ chunk lists

def parse_chunks(text: str, t_from: str, t_to: str) -> tuple:
    """Chunks from 'fzclaude log --chunks' output, within [t_from, t_to). Returns (chunks, notes)."""
    chunks, notes = [], []
    for line in text.split('\n'):
        m = CHUNK_LINE.match(line)
        if not m:
            continue
        cid, mins, cat, node, desc = m.groups()
        if not (t_from <= cid < t_to):
            continue
        if desc.endswith(' OPEN'):
            notes.append(f'chunk {cid} is still open: left out')
            continue
        if mins == '?':
            notes.append(f'chunk {cid} has no minutes: left out')
            continue
        if node == '(chunk':  # chunk Node outside scope: never matched by --btf, but be safe
            notes.append(f'chunk {cid} has its Node outside scope: left out')
            continue
        chunks.append({'chunk': cid, 'minutes': int(mins), 'category': cat, 'node': node, 'description': desc})
    return chunks, notes


def fetch_chunks(t_from: str, t_to: str, btf: str) -> str:
    exe = shutil.which('fzclaude')
    if not exe:
        fail('fzclaude not found on the PATH')
    p = subprocess.run([exe, 'log', '--since', t_from, '--until', t_to, '--btf', btf, '--chunks',
                        '--max', '1000000'], capture_output=True, text=True, timeout=600)
    if p.returncode != 0:
        fail(f'fzclaude failed: {p.stderr.strip() or p.stdout.strip()}')
    return p.stdout


def previous_decisions(client: str, ledger: dict, before: int) -> dict:
    """Node decisions from the most recent earlier session that has a nodes.tsv."""
    for s in reversed(client_sessions(ledger, client)):
        if s['session'] >= before:
            continue
        path = os.path.join(session_dir(client, s['session']), 'nodes.tsv')
        if os.path.exists(path):
            # The note comes along without its CHECK: mark: the earlier session was reviewed.
            return {r['node']: (r['decision'], re.sub(r'^CHECK:\s*', '', r.get('note', '')))
                    for r in read_tsv(path) if r['decision'] in ('yes', 'no', 'mixed')}
    return {}


def previous_chunk_decisions(client: str, ledger: dict, before: int) -> dict:
    """Chunk decisions made in earlier sessions, e.g. for chunks after the end of a session that
    ended early. The most recent session wins."""
    out = {}
    for s in client_sessions(ledger, client):
        if s['session'] >= before:
            continue
        path = os.path.join(session_dir(client, s['session']), 'chunks.tsv')
        if os.path.exists(path):
            for r in read_tsv(path):
                if r['decision'] in ('yes', 'no'):
                    out[r['chunk']] = (r['decision'], re.sub(r'^CHECK:\s*', '', r.get('note', '')))
    return out


# ------------------------------------------------------------------ commands

def cmd_client(args):
    cfg = load_config()
    c = cfg['clients'].get(args.client, {})
    for k in ('name', 'rate', 'currency', 'btf', 'billable', 'accounting_doc', 'invoice_prefix', 'send_to'):
        v = getattr(args, k)
        if v is not None:
            c[k] = v
    c.setdefault('currency', 'USD')
    c.setdefault('btf', 'WORK')
    c.setdefault('invoice_prefix', 'Invoice-')
    for k in ('name', 'rate'):
        if k not in c:
            fail(f'a new client needs --{k}')
    cfg['clients'][args.client] = c
    write_json(CONFIG_PATH, cfg)
    print(json.dumps({args.client: c}, indent=2))


def cmd_record(args):
    """Add a past session (made before this tool, or by hand) to the ledger."""
    cfg = load_config()
    c = client_cfg(cfg, args.client)
    ledger = load_ledger()
    if any(s['session'] == args.session for s in client_sessions(ledger, args.client)):
        fail(f'session #{args.session} for {args.client} is already in the ledger')
    for t in (args.t_from, args.t_to):
        if not stamp_ok(t):
            fail(f'not a YYYYmmddHHMM time stamp: {t}')
    rate = args.rate if args.rate is not None else c['rate']
    s = {'client': args.client, 'session': args.session, 'from': args.t_from, 'to': args.t_to,
         'minutes': round(args.hours * 60), 'hours': args.hours, 'rate': rate,
         'amount': round(args.hours * rate, 2), 'invoice': args.invoice or '', 'status': args.status,
         'sent': args.sent or '', 'paid': args.paid or '', 'note': args.note or ''}
    ledger['sessions'].append(s)
    write_json(LEDGER_PATH, ledger)
    print(f'Recorded session #{args.session} for {args.client}.')


def interval_problems(ss: list) -> list:
    out = []
    for a, b in zip(ss, ss[1:]):
        if b['from'] < a['to']:
            out.append(f"sessions #{a['session']} and #{b['session']} overlap ({a['to']} > {b['from']})")
        elif b['from'] > a['to']:
            gap_end = datetime.datetime.strptime(b['from'], '%Y%m%d%H%M')
            gap_start = datetime.datetime.strptime(a['to'], '%Y%m%d%H%M')
            if gap_end - gap_start > datetime.timedelta(minutes=1):
                out.append(f"gap between sessions #{a['session']} and #{b['session']}: {a['to']} to {b['from']}")
    return out


def cmd_status(args):
    cfg = load_config()
    ledger = load_ledger()
    clients = [args.client] if args.client else sorted(cfg['clients'])
    for client in clients:
        c = client_cfg(cfg, client)
        ss = client_sessions(ledger, client)
        print(f"{client}: {c['name']} ({c['btf']} chunks, {c['rate']} {c['currency']}/h)")
        if c.get('accounting_doc'):
            print(f"  Accounting document: {c['accounting_doc']}")
        rules = os.path.join(DATA_DIR, client, 'billable.md')
        if os.path.exists(rules):
            print(f"  What counts as billable: {rules}")
        print(f"  {'#':>3}  {'from':16}  {'to':16}  {'hours':>8}  {'amount':>10}  {'invoice':16}  status")
        for s in ss:
            billed = s.get('invoiced_amount', s['amount'])
            print(f"  {s['session']:>3}  {fmt_stamp(s['from'])}  {fmt_stamp(s['to'])}  {s['hours']:>8.2f}  "
                  f"{billed:>10.2f}  {s['invoice'] or '-':16}  {s['status']}"
                  + (f" (sent {s['sent']})" if s['sent'] else '') + (f" (paid {s['paid']})" if s['paid'] else ''))
        for p in interval_problems(ss):
            print(f'  ! {p}')
        if ss:
            print(f"  Not yet invoiced: from {fmt_stamp(ss[-1]['to'])} to now.")
        unpaid = [s for s in ss if s['status'] == 'sent']
        if unpaid:
            total = sum(s.get('invoiced_amount', s['amount']) for s in unpaid)
            print(f"  Sent but not marked paid: {len(unpaid)} ({total:.2f} {c['currency']}).")


def cmd_start(args):
    cfg = load_config()
    c = client_cfg(cfg, args.client)
    ledger = load_ledger()
    ss = client_sessions(ledger, args.client)
    if ss and ss[-1]['status'] in ('draft', 'reported') and not args.redo:
        fail(f"session #{ss[-1]['session']} is still a {ss[-1]['status']}: finish it, or start it again with --redo")
    if args.redo:
        if not ss or ss[-1]['status'] not in ('draft', 'reported'):
            fail('--redo is for a session that is not sent yet')
        s = ss[-1]
        t_from = s['from']
    else:
        n = ss[-1]['session'] + 1 if ss else 1
        if args.t_from:
            t_from = args.t_from
        elif ss:
            t_from = ss[-1]['to']
        else:
            fail('the first session needs --from')
        s = {'client': args.client, 'session': n, 'from': t_from, 'to': '', 'minutes': 0, 'hours': 0.0,
             'rate': c['rate'], 'amount': 0.0, 'invoice': '', 'status': 'draft', 'sent': '', 'paid': '', 'note': ''}
    t_to = args.t_to or datetime.date.today().strftime('%Y%m%d') + '0000'
    for t in (t_from, t_to):
        if not stamp_ok(t):
            fail(f'not a YYYYmmddHHMM time stamp: {t}')
    if t_to <= t_from:
        fail(f'the interval end {t_to} is not after its start {t_from}')
    s['to'] = t_to
    d = session_dir(args.client, s['session'])
    os.makedirs(d, exist_ok=True)

    raw = fetch_chunks(t_from, t_to, c['btf'])
    with open(os.path.join(d, 'chunks-raw.txt'), 'w') as f:
        f.write(raw)
    chunks, notes = parse_chunks(raw, t_from, t_to)
    chunk_rows = [{'decision': '', 'chunk': x['chunk'], 'minutes': x['minutes'], 'node': x['node'],
                   'description': x['description']} for x in chunks]
    write_tsv(os.path.join(d, 'all-chunks.tsv'), CHUNK_COLS, chunk_rows)

    # Keep decisions already made in this session (with --redo), else carry them over from the last one.
    nodes_path = os.path.join(d, 'nodes.tsv')
    kept = {r['node']: (r['decision'], r['source'], r.get('note', '')) for r in read_tsv(nodes_path)} \
        if os.path.exists(nodes_path) else {}
    prev = previous_decisions(args.client, ledger, s['session'])
    per_node = {}
    for x in chunks:
        p = per_node.setdefault(x['node'], {'node': x['node'], 'chunks': 0, 'minutes': 0,
                                            'description': x['description'], 'note': ''})
        p['chunks'] += 1
        p['minutes'] += x['minutes']
    rows = []
    for p in sorted(per_node.values(), key=lambda p: -p['minutes']):
        if p['node'] in kept and kept[p['node']][0] != '?':
            p['decision'], p['source'], p['note'] = kept[p['node']]
        elif p['node'] in prev:
            (p['decision'], p['note']), p['source'] = prev[p['node']], 'prev'
        else:
            p['decision'], p['source'] = '?', ''
        rows.append(p)
    write_tsv(nodes_path, NODE_COLS, rows)

    # Chunk decisions: keep those of this session (with --redo), else take those made in earlier sessions.
    chunks_path = os.path.join(d, 'chunks.tsv')
    have = {r['chunk']: r for r in read_tsv(chunks_path)} if os.path.exists(chunks_path) else {}
    prev_c = previous_chunk_decisions(args.client, ledger, s['session'])
    seed = []
    for x in chunk_rows:
        if x['chunk'] in have:
            seed.append(have[x['chunk']])
        elif x['chunk'] in prev_c:
            seed.append(dict(x, decision=prev_c[x['chunk']][0], source='prev', note=prev_c[x['chunk']][1]))
    write_tsv(chunks_path, MIXED_COLS, seed)
    mixed_rows = sync_mixed(d, rows, chunk_rows)
    carried = sum(1 for r in mixed_rows if r.get('source') == 'prev')

    if not args.redo:
        ledger['sessions'].append(s)
    write_json(LEDGER_PATH, ledger)
    total = sum(x['minutes'] for x in chunks)
    print(f"Session #{s['session']} for {args.client}: {fmt_stamp(t_from)} to {fmt_stamp(t_to)}")
    print(f"  {len(chunks)} {c['btf']} chunks, {total} mins ({total / 60:.2f} h), {len(rows)} Nodes.")
    print(f"  Node decisions: {sum(r['source'] == 'prev' for r in rows)} carried over from the last session, "
          f"{sum(r['decision'] == '?' for r in rows)} to decide.")
    print(f"  Chunks of mixed Nodes: {len(mixed_rows)}, of which {carried} decided in an earlier session.")
    for n in notes:
        print(f'  note: {n}')
    print(f'  Files: {d}')


# ------------------------------------------------------------------ review page data (used by review.py)

class ReviewError(Exception):
    pass


def review_session(client: str, n=None):
    cfg = load_config()
    if client not in cfg['clients']:
        raise ReviewError(f'no client "{client}"')
    ledger = load_ledger()
    ss = client_sessions(ledger, client)
    if not ss:
        raise ReviewError(f'no sessions for {client}')
    s = ss[-1] if n is None else next((x for x in ss if x['session'] == n), None)
    if s is None:
        raise ReviewError(f'no session #{n} for {client}')
    d = session_dir(client, s['session'])
    if not os.path.exists(os.path.join(d, 'nodes.tsv')):
        raise ReviewError(f"session #{s['session']} has no nodes.tsv (was it started with this tool?)")
    return cfg['clients'][client], ledger, s, d


def review_data(client: str, n=None) -> dict:
    """Everything the review page shows for a session."""
    c, ledger, s, d = review_session(client, n)
    nodes = read_tsv(os.path.join(d, 'nodes.tsv'))
    all_chunks = read_tsv(os.path.join(d, 'all-chunks.tsv'))
    mixed = sync_mixed(d, nodes, all_chunks)
    for r in nodes:
        r['minutes'] = int(r['minutes'])
        r['chunks'] = int(r['chunks'])
        r.setdefault('note', '')
    for r in mixed:
        r['minutes'] = int(r['minutes'])
    return {
        'client': client, 'name': c['name'], 'session': s['session'], 'status': s['status'],
        'from': s['from'], 'to': s['to'], 'planned_to': s.get('planned_to', ''),
        'rate': s['rate'], 'currency': c.get('currency', 'USD'), 'btf': c.get('btf', 'WORK'),
        'formalizer_web': c.get('formalizer_web', 'http://localhost'),
        'nodes': nodes, 'mixed': mixed,
        'chunks': [[r['chunk'], int(r['minutes']), r['node']] for r in all_chunks],
        'dir': d,
    }


def review_apply(client: str, n, kind: str, payload: dict) -> dict:
    """Apply one change from the review page, then return the session's data again."""
    c, ledger, s, d = review_session(client, n)
    if s['status'] in ('sent', 'paid'):
        raise ReviewError(f"session #{s['session']} is already {s['status']}")
    note = payload.get('note')
    if note is not None:
        note = ' '.join(str(note).split())  # one line, no tabs
    if kind == 'node':
        path = os.path.join(d, 'nodes.tsv')
        rows = read_tsv(path)
        r = next((x for x in rows if x['node'] == payload.get('node')), None)
        if r is None:
            raise ReviewError(f"no Node {payload.get('node')} in this session")
        dec = payload.get('decision', r['decision'])
        if dec not in DECISIONS:
            raise ReviewError(f'decision must be one of {", ".join(DECISIONS)}')
        if dec != r['decision']:
            r['decision'], r['source'] = dec, 'randal'
        if note is not None:
            r['note'] = note
        write_tsv(path, NODE_COLS, rows)
        sync_mixed(d, rows, read_tsv(os.path.join(d, 'all-chunks.tsv')))
    elif kind == 'chunk':
        nodes = read_tsv(os.path.join(d, 'nodes.tsv'))
        rows = sync_mixed(d, nodes, read_tsv(os.path.join(d, 'all-chunks.tsv')))
        r = next((x for x in rows if x['chunk'] == payload.get('chunk')), None)
        if r is None:
            raise ReviewError(f"no chunk {payload.get('chunk')} of a mixed Node in this session")
        dec = payload.get('decision', r['decision'])
        if dec not in CHUNK_DECISIONS:
            raise ReviewError(f'decision must be one of {", ".join(CHUNK_DECISIONS)}')
        if dec != r['decision']:
            r['decision'], r['source'] = dec, 'randal'
        if note is not None:
            r['note'] = note
        write_tsv(os.path.join(d, 'chunks.tsv'), MIXED_COLS, rows)
    elif kind == 'end':
        t = str(payload.get('to', '')).strip()
        if t and (not stamp_ok(t) or not (s['from'] < t <= s['to'])):
            raise ReviewError(f"the end must be a time stamp after {s['from']} and not after {s['to']}")
        if t and t != s['to']:
            s['planned_to'] = t
        else:
            s.pop('planned_to', None)
        write_json(LEDGER_PATH, ledger)
    else:
        raise ReviewError(f'unknown change: {kind}')
    return review_data(client, s['session'])


def session_files(args):
    ledger = load_ledger()
    s = find_session(ledger, args.client, args.session)
    d = session_dir(args.client, s['session'])
    if not os.path.exists(os.path.join(d, 'nodes.tsv')):
        fail(f"session #{s['session']} has no nodes.tsv (was it started with this tool?)")
    return ledger, s, d


def sync_mixed(d: str, nodes: list, all_chunks: list) -> list:
    """chunks.tsv holds the chunks of mixed Nodes, keeping decisions already made."""
    path = os.path.join(d, 'chunks.tsv')
    old = {r['chunk']: r for r in read_tsv(path)} if os.path.exists(path) else {}
    mixed = {r['node'] for r in nodes if r['decision'] == 'mixed'}
    rows = []
    for x in all_chunks:
        if x['node'] in mixed:
            r = dict(x)
            o = old.get(x['chunk'], {})
            r['decision'] = o.get('decision', '?') or '?'
            r['source'] = o.get('source', '')
            r['note'] = o.get('note', '')
            rows.append(r)
    write_tsv(path, MIXED_COLS, rows)
    return rows


def cut_stamp(args, s: dict) -> str:
    """The end of the interval to report: --to (to end the session early, e.g. to keep the amount
    within a budget), else the end chosen on the review page, else the session's end."""
    t = getattr(args, 'to', None) or s.get('planned_to') or s['to']
    if not stamp_ok(t):
        fail(f'not a YYYYmmddHHMM time stamp: {t}')
    if not (s['from'] < t <= s['to']):
        fail(f"--to must be after {s['from']} and not after the session's end {s['to']}")
    return t


def chunk_states(d: str, t_to: str) -> list:
    """Every chunk before t_to with its state: 'yes' (billable), 'no', or '?' (not yet decided)."""
    nodes = {r['node']: r['decision'] for r in read_tsv(os.path.join(d, 'nodes.tsv'))}
    path = os.path.join(d, 'chunks.tsv')
    chunk_dec = {r['chunk']: r['decision'] for r in read_tsv(path)} if os.path.exists(path) else {}
    out = []
    for r in read_tsv(os.path.join(d, 'all-chunks.tsv')):
        if r['chunk'] >= t_to:
            continue
        nd = nodes.get(r['node'], '?')
        st = chunk_dec.get(r['chunk'], '?') if nd == 'mixed' else nd
        out.append(dict(r, state=st if st in ('yes', 'no') else '?'))
    return sorted(out, key=lambda r: r['chunk'])


def cmd_fit(args):
    """How the amount adds up over the session, to choose an end that keeps it within a budget."""
    cfg = load_config()
    c = client_cfg(cfg, args.client)
    ledger, s, d = session_files(args)
    nodes = read_tsv(os.path.join(d, 'nodes.tsv'))
    sync_mixed(d, nodes, read_tsv(os.path.join(d, 'all-chunks.tsv')))
    rows = chunk_states(d, s['to'])
    rate = s['rate']
    low = high = 0
    months, best_safe, best_maybe = [], None, None
    cur_month = None
    by_day = {}
    for r in rows:
        by_day.setdefault(r['chunk'][:8], []).append(r)
    for day in sorted(by_day):
        for r in by_day[day]:
            m = int(r['minutes'])
            if r['state'] == 'yes':
                low += m
                high += m
            elif r['state'] == '?':
                high += m
        nxt = (datetime.datetime.strptime(day, '%Y%m%d') + datetime.timedelta(days=1)).strftime('%Y%m%d') + '0000'
        lo_amt, hi_amt = round(low / 60, 2) * rate, round(high / 60, 2) * rate
        if hi_amt <= args.max_amount:
            best_safe = (nxt, lo_amt, hi_amt)
        if lo_amt <= args.max_amount:
            best_maybe = (nxt, lo_amt, hi_amt)
        if day[:6] != cur_month:
            cur_month = day[:6]
            months.append([cur_month, lo_amt, hi_amt])
        else:
            months[-1][1:] = [lo_amt, hi_amt]
    cur = c['currency']
    print(f"Session #{s['session']}: amount so far at the end of each month ({cur}, decided only - with undecided):")
    for mon, lo_amt, hi_amt in months:
        print(f"  {mon[:4]}-{mon[4:]}: {lo_amt:>10.2f} - {hi_amt:>10.2f}")
    if best_safe:
        print(f"  Within {args.max_amount:.2f} for certain: end the session at {best_safe[0]} "
              f"({best_safe[1]:.2f} - {best_safe[2]:.2f}).")
    if best_maybe and best_maybe != best_safe:
        print(f"  Within {args.max_amount:.2f} only if undecided items turn out 'no': up to {best_maybe[0]}.")
    undecided = sum(1 for r in rows if r['state'] == '?' and (not best_maybe or r['chunk'] < best_maybe[0]))
    print(f"  Undecided chunks before that end: {undecided}. Decide those, run fit again, then: "
          f"invoicing.py report --to <stamp>")


def cmd_import(args):
    """Chunk decisions from files of lines chunk<TAB>yes|no|?<TAB>reason (e.g. from Claude's subagents)
    into chunks.tsv. Only chunks of mixed Nodes; decisions Randal made are kept unless --force."""
    ledger, s, d = session_files(args)
    nodes = read_tsv(os.path.join(d, 'nodes.tsv'))
    rows = sync_mixed(d, nodes, read_tsv(os.path.join(d, 'all-chunks.tsv')))
    by_id = {r['chunk']: r for r in rows}
    done = skipped = 0
    for path in args.files:
        with open(path) as f:
            for i, line in enumerate(f, 1):
                parts = line.rstrip('\n').split('\t')
                if not line.strip():
                    continue
                if len(parts) < 2 or parts[1] not in CHUNK_DECISIONS:
                    fail(f'{path}:{i}: expected chunk<TAB>yes|no|?<TAB>reason')
                r = by_id.get(parts[0])
                if r is None:
                    print(f'  {path}:{i}: chunk {parts[0]} is not a chunk of a mixed Node: skipped')
                    skipped += 1
                    continue
                if r.get('source') == 'randal' and not args.force:
                    skipped += 1
                    continue
                r['decision'], r['source'] = parts[1], args.source
                r['note'] = ' '.join(parts[2].split()) if len(parts) > 2 else ''
                done += 1
    write_tsv(os.path.join(d, 'chunks.tsv'), MIXED_COLS, rows)
    print(f'Imported {done} chunk decisions, skipped {skipped}.')


def cmd_check(args):
    ledger, s, d = session_files(args)
    t_to = cut_stamp(args, s)
    nodes_all = read_tsv(os.path.join(d, 'nodes.tsv'))
    all_chunks_full = read_tsv(os.path.join(d, 'all-chunks.tsv'))
    mixed_rows = [r for r in sync_mixed(d, nodes_all, all_chunks_full) if r['chunk'] < t_to]
    all_chunks = [r for r in all_chunks_full if r['chunk'] < t_to]
    in_cut = {r['node'] for r in all_chunks}
    nodes = [r for r in nodes_all if r['node'] in in_cut]
    bad = [r for r in nodes if r['decision'] not in DECISIONS]
    for r in bad:
        print(f"  ! Node {r['node']}: decision '{r['decision']}' is not one of {', '.join(DECISIONS)}")
    bad_c = [r for r in mixed_rows if r['decision'] not in CHUNK_DECISIONS]
    for r in bad_c:
        print(f"  ! chunk {r['chunk']}: decision '{r['decision']}' is not one of {', '.join(CHUNK_DECISIONS)}")
    mins = {k: 0 for k in DECISIONS}
    for r in nodes:
        if r['decision'] in mins:
            mins[r['decision']] += int(r['minutes'])
    print(f"Session #{s['session']} ({fmt_stamp(s['from'])} to {fmt_stamp(t_to)}), {d}")
    print('  Nodes: ' + ', '.join(f"{sum(r['decision'] == k for r in nodes)} {k} ({mins[k] / 60:.1f} h)"
                                    for k in DECISIONS))
    print('  Chunks of mixed Nodes (chunks.tsv): '
          + ', '.join(f"{sum(r['decision'] == k for r in mixed_rows)} {k}" for k in CHUNK_DECISIONS))
    undecided = [r for r in nodes if r['decision'] == '?']
    if args.list:
        for r in undecided[:args.list]:
            print(f"  ? {r['node']} {r['chunks']:>3} chunks {int(r['minutes']) / 60:6.1f} h  {r['description']}")
        for r in [r for r in mixed_rows if r['decision'] == '?'][:args.list]:
            print(f"  ? chunk {r['chunk']} {r['minutes']:>4} mins  {r['node']} {r['description']}")
    ready = not bad and not bad_c and not undecided and not any(r['decision'] == '?' for r in mixed_rows)
    print('  Ready for the report.' if ready else '  Not ready: decide the ? items (see README).')
    return ready


def day_lines(selected: list) -> tuple:
    days = {}
    for r in selected:
        days.setdefault(r['chunk'][:8], []).append(int(r['minutes']))
    detail = [f"{day}: sum([{', '.join(str(m) for m in ms)}]) = {sum(ms)} mins" for day, ms in sorted(days.items())]
    compact = [f'{day}, {sum(ms)}' for day, ms in sorted(days.items())]
    return detail, compact


def cmd_report(args):
    cfg = load_config()
    c = client_cfg(cfg, args.client)
    ledger, s, d = session_files(args)
    if s['status'] in ('sent', 'paid') and not args.force:
        fail(f"session #{s['session']} is already {s['status']}: use --force to remake its report")
    t_to = cut_stamp(args, s)
    args.list = 0
    if not cmd_check(args):
        fail('the report needs every Node and every chunk of a mixed Node decided (before the end)')
    rows = chunk_states(d, t_to)
    selected = [r for r in rows if r['state'] == 'yes']
    total = sum(int(r['minutes']) for r in selected)
    hours = round(total / 60, 2)
    amount = round(hours * s['rate'], 2)
    detail, compact = day_lines(selected)
    paras = [f"Accounting session #{s['session']}: From {s['from']} to {t_to}",
             f"This resulted in {len(rows)} Log chunks associated with the {c['btf']} Boolean Tag Flag (BTF), "
             f"of which {len(selected)} were selected as associated with the work invoiced.",
             'Selected Log chunks:',
             '[' + ', '.join(f"'{r['chunk']}'" for r in selected) + ']',
             'Minutes in Log chunks each day and their sum:',
             '\n'.join(detail),
             'Days and sums of minutes:',
             '\n'.join(compact),
             'Total minutes:', str(total),
             'Total hours:', f'{hours:.2f}']
    text = '\n\n'.join(paras) + '\n'
    with open(os.path.join(d, 'section.txt'), 'w') as f:
        f.write(text)
    if t_to != s['to']:
        print(f"  The session now ends at {t_to} (was {s['to']}); the next session starts there.")
    s.update({'to': t_to, 'minutes': total, 'hours': hours, 'amount': amount})
    if s['status'] == 'draft':
        s['status'] = 'reported'
    write_json(LEDGER_PATH, ledger)
    print(f"  {len(selected)} chunks selected on {len(compact)} days: {total} mins = {hours:.2f} h")
    print(f"  At {s['rate']:.2f} {c['currency']}/h: {amount:.2f} {c['currency']}")
    print(f"  Accounting section: {os.path.join(d, 'section.txt')}")


def next_invoice_number(ledger: dict, year: int) -> str:
    """YYYY-NN, one more than the highest number of that year in the ledger (all clients)."""
    nums = [int(m.group(1)) for s in ledger['sessions']
            for m in [re.search(rf'{year}-(\d+)', s.get('invoice', ''))] if m]
    return f'{year}-{max(nums, default=0) + 1:02d}'


def month_rows(compact: list) -> list:
    """(month, [(day, minutes)]) from the 'YYYYmmdd, minutes' lines."""
    months = {}
    for line in compact:
        day, mins = line.split(', ')
        months.setdefault(day[:6], []).append((day, int(mins)))
    return sorted(months.items())


def invoice_html(payee: dict, c: dict, s: dict, number: str, date: datetime.date, quantity: float,
                 compact: list) -> str:
    e = html.escape
    cur = '$' if c['currency'] == 'USD' else c['currency'] + ' '
    amount = round(quantity * s['rate'], 2)
    first = datetime.datetime.strptime(s['from'], '%Y%m%d%H%M')
    last = datetime.datetime.strptime(s['to'], '%Y%m%d%H%M') - datetime.timedelta(minutes=1)
    period = f"{first:%Y-%m-%d} to {last:%Y-%m-%d}"
    qty = f'{quantity:.2f}'.rstrip('0').rstrip('.')
    # **text** in a configured line is set in bold.
    lines = lambda xs: '<br>'.join(re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', e(x)) for x in xs)
    sig_img = ''
    if payee.get('signature_image'):
        ipath = os.path.expanduser(payee['signature_image'])
        if not os.path.exists(ipath):
            fail(f'signature_image {ipath} not found')
        mime = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.gif': 'image/gif'}.get(
            os.path.splitext(ipath)[1].lower(), 'image/png')
        with open(ipath, 'rb') as f:
            sig_img = f'<img class="sigimg" src="data:{mime};base64,{base64.b64encode(f.read()).decode()}"><br>'
    months = ''
    for month, days in month_rows(compact):
        m = datetime.datetime.strptime(month, '%Y%m')
        tot = sum(x for _, x in days)
        cells = ''.join(f'<tr><td>{d[:4]}-{d[4:6]}-{d[6:]}</td><td class="r">{x}</td></tr>' for d, x in days)
        months += (f'<table class="days"><tr><th colspan="2">{m:%B %Y}</th></tr>{cells}'
                   f'<tr class="tot"><td>{len(days)} days</td><td class="r">{tot} min = {tot / 60:.2f} h</td></tr></table>')
    total = sum(int(x.split(', ')[1]) for x in compact)
    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Invoice {e(number)}</title><style>
@page {{ size: letter; margin: 0.75in; }}
body {{ font-family: 'Helvetica Neue', Arial, sans-serif; color: #222; font-size: 10.5pt; }}
h1 {{ font-size: 30pt; letter-spacing: 3px; margin: 0; color: #1d3b5a; }}
.num {{ font-size: 12pt; margin-top: 2px; color: #555; }}
.from {{ display: flex; justify-content: space-between; border-bottom: 2px solid #1d3b5a;
         padding: 18px 0 8px; margin-bottom: 22px; }}
.from b {{ font-size: 12pt; }}
.label {{ font-weight: bold; color: #1d3b5a; margin-top: 18px; }}
table.items {{ width: 100%; border-collapse: collapse; margin-top: 26px; }}
table.items th {{ text-align: left; border-bottom: 1px solid #999; padding: 6px 4px; color: #1d3b5a; }}
table.items td {{ padding: 8px 4px; vertical-align: top; }}
.r {{ text-align: right; }}
.sub {{ color: #555; font-size: 9.5pt; }}
table.sums {{ margin: 24px 0 0 auto; border-collapse: collapse; }}
table.sums td {{ padding: 4px 8px; }}
table.sums tr.total td {{ border-top: 2px solid #1d3b5a; font-weight: bold; font-size: 12pt; }}
.sign {{ margin-top: 40px; }}
.sigimg {{ height: 0.75in; margin: 4px 0 -2px -6px; }}
.attach {{ page-break-before: always; }}
.attach h2 {{ font-size: 14pt; color: #1d3b5a; }}
.cols {{ columns: 3; column-gap: 18px; }}
table.days {{ break-inside: avoid; border-collapse: collapse; width: 100%; margin-bottom: 12px; font-size: 9pt; }}
table.days th {{ text-align: left; border-bottom: 1px solid #999; }}
table.days tr.tot td {{ border-top: 1px solid #ccc; font-weight: bold; }}
</style></head><body>
<h1>INVOICE</h1><div class="num">INVOICE {e(number)}</div>
<div class="from"><b>{e(payee['name'])}</b><span>{e(payee['address'])}</span></div>
<div class="label">BILL TO:</div>
<div>{lines(c['bill_to'])}</div>
<table class="items">
<tr><th>PARTICULARS</th><th class="r">UNIT COST</th><th class="r">QUANTITY (h)</th><th class="r">AMOUNT</th></tr>
<tr><td>{e(c['particulars'])}<div class="sub">{e(c.get('particulars_prefix', ''))}{period}</div></td>
<td class="r">{cur}{s['rate']:.2f}</td><td class="r">{qty}</td><td class="r">{cur}{amount:,.2f}</td></tr>
</table>
<table class="sums"><tr><td>Subtotal</td><td class="r">{cur}{amount:,.2f}</td></tr>
<tr class="total"><td>TOTAL</td><td class="r">{cur}{amount:,.2f}</td></tr></table>
<div class="label">REMARKS:</div>
<div>Further detailing provided in the attachment (page 2).<br>{lines(payee['payment'])}</div>
<div class="sign">{date:%B %-d, %Y}<br>{sig_img}{lines(payee['signature'])}</div>
<div class="attach"><h2>Attachment to invoice {e(number)}: minutes of work per day</h2>
<p>{e(c['particulars'])}, {period}. Days with logged work, with minutes per day.
Total: {total} minutes = {total / 60:.2f} hours.</p>
<div class="cols">{months}</div></div>
</body></html>
"""


def find_chrome() -> str:
    for name in ('google-chrome', 'chromium', 'chromium-browser'):
        if shutil.which(name):
            return shutil.which(name)
    fail('no Chrome or Chromium found to print the PDF')


def cmd_invoice(args):
    cfg = load_config()
    c = client_cfg(cfg, args.client)
    payee = cfg.get('payee')
    missing = [k for k in ('bill_to', 'particulars') if k not in c] + \
              ([] if payee else ['payee (top level)'])
    if missing:
        fail(f"config.json lacks {', '.join(missing)}: see README.md, 'Invoice details'")
    ledger, s, d = session_files(args)
    if s['status'] not in ('reported', 'sent') and not args.force:
        fail(f"session #{s['session']} is {s['status']}: make its report first")
    date = datetime.date.fromisoformat(args.date) if args.date else datetime.date.today()
    number = args.number or s.get('invoice', '').replace(c['invoice_prefix'], '') or next_invoice_number(ledger, date.year)
    section = open(os.path.join(d, 'section.txt')).read()
    compact = re.findall(r'^\d{8}, \d+$', section, re.M)
    quantity = round(s['minutes'] / 60) if args.whole_hours else s['hours']
    page = invoice_html(payee, c, s, number, date, quantity, compact)
    hpath = os.path.join(d, 'invoice.html')
    with open(hpath, 'w') as f:
        f.write(page)
    out_dir = os.path.expanduser(c.get('invoice_dir', '~/images/notes'))
    pdf = os.path.join(out_dir, f"{c['invoice_prefix']}{number}.pdf")
    if os.path.exists(pdf) and not args.force:
        fail(f'{pdf} exists: use --force to make it again')
    profile = os.path.join(d, '.chrome-profile')
    p = subprocess.run([find_chrome(), '--headless', '--disable-gpu', '--no-pdf-header-footer',
                        f'--user-data-dir={profile}', f'--print-to-pdf={pdf}', 'file://' + hpath],
                       capture_output=True, text=True, timeout=120)
    shutil.rmtree(profile, ignore_errors=True)
    if not os.path.exists(pdf):
        fail(f'Chrome made no PDF: {p.stderr.strip()[-500:]}')
    amount = round(quantity * s['rate'], 2)
    s.update({'invoice': c['invoice_prefix'] + number, 'pdf': pdf, 'invoiced_hours': quantity,
              'invoiced_amount': amount})
    write_json(LEDGER_PATH, ledger)
    print(f"  {c['invoice_prefix']}{number}: {quantity} h at {s['rate']:.2f} = {amount:,.2f} {c['currency']}")
    print(f'  PDF: {pdf}')
    print(f'  HTML: {hpath}')


def invoice_label(s: dict) -> str:
    return s.get('invoice') or 'no invoice number'


def cmd_sent(args):
    """Record that a session's invoice was sent. Also fills in the number or date of an older
    invoice: a session already paid stays paid."""
    ledger = load_ledger()
    s = find_session(ledger, args.client, args.session)
    if s['status'] not in ('reported', 'sent', 'paid') and not args.force:
        fail(f"session #{s['session']} is {s['status']}: make its report first")
    if args.invoice:
        s['invoice'] = args.invoice
    elif not s.get('invoice'):
        print(f"  Session #{s['session']} has no invoice number; give --invoice if you know it.")
    if s['status'] != 'paid':
        s['status'] = 'sent'
    s['sent'] = args.date or datetime.date.today().isoformat()
    for k in ('pdf', 'link'):
        if getattr(args, k):
            s[k] = getattr(args, k)
    write_json(LEDGER_PATH, ledger)
    print(f"Session #{s['session']} ({invoice_label(s)}) sent on {s['sent']}"
          + (f", paid on {s['paid']}." if s['status'] == 'paid' else '.'))


def cmd_paid(args):
    ledger = load_ledger()
    s = find_session(ledger, args.client, args.session)
    if s['status'] not in ('sent', 'paid') and not args.force:
        fail(f"session #{s['session']} is {s['status']}, not sent")
    s.update({'status': 'paid', 'paid': args.date or datetime.date.today().isoformat()})
    write_json(LEDGER_PATH, ledger)
    print(f"Session #{s['session']} ({invoice_label(s)}) paid on {s['paid']}.")


def build_parser():
    ap = argparse.ArgumentParser(description='Invoices for work logged in the Formalizer, and a ledger of the '
                                             f'intervals invoiced. Data: {DATA_DIR}')
    sub = ap.add_subparsers(dest='cmd', required=True)

    def client_arg(p, required=True):
        p.add_argument('--client', default=None if not required else 'ccf-bec',
                       help='client key (default: ccf-bec)' if required else 'client key (default: all)')

    p = sub.add_parser('client', help='add or change a client (rate, BTF, documents)')
    p.add_argument('client')
    p.add_argument('--name')
    p.add_argument('--rate', type=float)
    p.add_argument('--currency')
    p.add_argument('--btf', choices=('WORK', 'SELFWORK', 'SYSTEM', 'OTHER', 'NONE'))
    p.add_argument('--billable', help='what counts as billable work, for the Node decisions')
    p.add_argument('--accounting-doc', dest='accounting_doc', help='URL of the accounting document')
    p.add_argument('--invoice-prefix', dest='invoice_prefix')
    p.add_argument('--send-to', dest='send_to', help='who receives the invoice')

    p = sub.add_parser('status', help='the ledger: sessions, intervals, gaps, what is not yet invoiced')
    client_arg(p, required=False)

    p = sub.add_parser('record', help='add a past session to the ledger')
    client_arg(p)
    p.add_argument('--session', type=int, required=True)
    p.add_argument('--from', dest='t_from', required=True, help='YYYYmmddHHMM')
    p.add_argument('--to', dest='t_to', required=True, help='YYYYmmddHHMM')
    p.add_argument('--hours', type=float, required=True)
    p.add_argument('--rate', type=float)
    p.add_argument('--invoice')
    p.add_argument('--status', choices=STATUSES, default='sent')
    p.add_argument('--sent', help='YYYY-MM-DD')
    p.add_argument('--paid', help='YYYY-MM-DD')
    p.add_argument('--note')

    p = sub.add_parser('start', help='start the next session: list its chunks and Nodes')
    client_arg(p)
    p.add_argument('--from', dest='t_from', help='YYYYmmddHHMM (default: end of the last session)')
    p.add_argument('--to', dest='t_to', help='YYYYmmddHHMM (default: today 00:00)')
    p.add_argument('--redo', action='store_true', help='list the chunks of the unsent session again, keeping decisions')

    p = sub.add_parser('check', help='progress of the Node and chunk decisions')
    client_arg(p)
    p.add_argument('--session', type=int)
    p.add_argument('--to', help='YYYYmmddHHMM: only what comes before this end (see fit)')
    p.add_argument('--list', type=int, default=0, help='also list up to this many undecided items')

    p = sub.add_parser('import', help='load chunk decisions (chunk, yes|no|?, reason) into chunks.tsv')
    client_arg(p)
    p.add_argument('--session', type=int)
    p.add_argument('--source', default='claude', help='who decided (default: claude)')
    p.add_argument('--force', action='store_true', help="also replace decisions Randal made")
    p.add_argument('files', nargs='+')

    p = sub.add_parser('fit', help='how the amount adds up, to end the session within a budget')
    client_arg(p)
    p.add_argument('--session', type=int)
    p.add_argument('--max-amount', dest='max_amount', type=float, required=True)

    p = sub.add_parser('report', help='make the accounting section and the amount')
    client_arg(p)
    p.add_argument('--session', type=int)
    p.add_argument('--to', help='YYYYmmddHHMM: end the session here (earlier than planned, e.g. to stay '
                                'within a budget); the next session starts there')
    p.add_argument('--force', action='store_true')

    p = sub.add_parser('invoice', help='make the invoice PDF for a reported session')
    client_arg(p)
    p.add_argument('--session', type=int)
    p.add_argument('--number', help='YYYY-NN (default: the next number of the year in the ledger)')
    p.add_argument('--date', help='invoice date YYYY-MM-DD (default: today)')
    p.add_argument('--whole-hours', action='store_true', help='bill the hours rounded to whole hours')
    p.add_argument('--force', action='store_true', help='make the PDF again, or for a session not yet reported')

    p = sub.add_parser('sent', help='record that the invoice was sent')
    client_arg(p)
    p.add_argument('--session', type=int)
    p.add_argument('--invoice', help='e.g. Invoice-2026-01 (default: the one the invoice command made). '
                                     'Also fills in the number of an older invoice; a paid session stays paid.')
    p.add_argument('--date', help='YYYY-MM-DD (default: today)')
    p.add_argument('--pdf')
    p.add_argument('--link')
    p.add_argument('--force', action='store_true')

    p = sub.add_parser('paid', help='record that the invoice was paid')
    client_arg(p)
    p.add_argument('--session', type=int)
    p.add_argument('--date', help='YYYY-MM-DD (default: today)')
    p.add_argument('--force', action='store_true')
    return ap


COMMANDS = {'client': cmd_client, 'status': cmd_status, 'record': cmd_record, 'start': cmd_start,
            'check': cmd_check, 'import': cmd_import, 'fit': cmd_fit, 'report': cmd_report,
            'invoice': cmd_invoice, 'sent': cmd_sent, 'paid': cmd_paid}


def main():
    args = build_parser().parse_args()
    COMMANDS[args.cmd](args)


if __name__ == '__main__':
    main()
