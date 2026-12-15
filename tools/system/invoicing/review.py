#!/usr/bin/env python3
"""review.py - Review page for an invoicing session, in your browser.

Shows the Node and chunk decisions of the session (by default the client's latest), the amount
for the chosen end of the session, and month-by-month totals. Changes made on the page are saved
right away in the session's files (nodes.tsv, chunks.tsv) and in the ledger (the chosen end).

This is for Randal to run; it serves the page on this machine only (127.0.0.1).

    python3 ~/src/formalizer/tools/system/invoicing/review.py [--client ccf-bec] [--session N] [--port 8713]

Stop it with Ctrl-C. See README.md.
"""

import argparse
import json
import os
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import invoicing  # noqa: E402

LOCK = threading.Lock()


def make_handler(client: str, session):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *a):
            pass

        def send_json(self, code: int, data):
            body = json.dumps(data).encode()
            self.send_response(code)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = self.path.split('?')[0]
            if path in ('/', '/index.html'):
                with open(os.path.join(HERE, 'review.html'), 'rb') as f:
                    body = f.read()
                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif path == '/api/data':
                try:
                    with LOCK:
                        self.send_json(200, invoicing.review_data(client, session))
                except invoicing.ReviewError as e:
                    self.send_json(400, {'error': str(e)})
            else:
                self.send_json(404, {'error': 'not found'})

        def do_POST(self):
            kind = self.path.split('?')[0].rsplit('/', 1)[-1]
            try:
                n = int(self.headers.get('Content-Length', '0'))
                payload = json.loads(self.rfile.read(n) or b'{}')
                with LOCK:
                    self.send_json(200, invoicing.review_apply(client, session, kind, payload))
            except (invoicing.ReviewError, ValueError) as e:
                self.send_json(400, {'error': str(e)})

    return Handler


def main():
    ap = argparse.ArgumentParser(description='Review page for an invoicing session.')
    ap.add_argument('--client', default='ccf-bec')
    ap.add_argument('--session', type=int, help='session number (default: the latest)')
    ap.add_argument('--port', type=int, default=8713, help='first port to try (default 8713)')
    ap.add_argument('--no-browser', action='store_true')
    args = ap.parse_args()
    try:
        d = invoicing.review_data(args.client, args.session)
    except invoicing.ReviewError as e:
        sys.exit(f'review: {e}')
    httpd = None
    for port in range(args.port, args.port + 10):  # fzclaude-web uses 8712; take the first free port
        try:
            httpd = ThreadingHTTPServer(('127.0.0.1', port), make_handler(args.client, args.session))
            break
        except OSError:
            continue
    if httpd is None:
        sys.exit(f'review: no free port between {args.port} and {args.port + 9}')
    url = f'http://127.0.0.1:{port}/'
    print(f"Reviewing {args.client} session #{d['session']} at {url}  (Ctrl-C to stop)")
    if not args.no_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print()


if __name__ == '__main__':
    main()
