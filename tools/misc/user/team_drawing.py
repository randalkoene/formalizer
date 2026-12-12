#!/usr/bin/python3
#
# team_drawing.py
#
# Randal A. Koene, 20261212
#
# Draws the Team Member Activities diagram (who works on which project) from the
# Formalizer, in place of the hand-made Google Drawing. It reads the same data as
# team_overview.py:
#   - active people: person Nodes on team-interns-active (green box) or team-staff
#     (blue box); their projects are their cluster superiors;
#   - the main project: main=<cluster Node ID> in the person's @MEMBER line (blue line;
#     other projects get a black line);
#   - the display name: short=<name> in @MEMBER (spaces written as _), otherwise the
#     first name, with the last initial when two people shown share a first name;
#   - the clusters: dependencies of CCF-ACTIVITY-CLUSTERS, shown by their @LABEL: ...@
#     and grouped by category: a superior Node with @CATEGORY: <name> order=<n>@;
#   - the Connected Alumni column: people on team-alumni with contact=yes (green if
#     they were interns, i.e. their @MEMBER line has handoff= or after=, the intern-only keys);
#   - a red star marks the newest team member(s): the latest start= among active people.
#
# Command line:
#   team_drawing.py [-o <output base>] [--layout tall|wide] [--aspect W:H] [--no-png]
#                   [--data <file>] [--dump-data <file>]
#
#   Writes <output base>.svg and, with Inkscape or ImageMagick, <output base>.png
#   (default output base: ./team_activities). --layout wide puts the categories in two
#   columns of project boxes and the people in two columns per side, which gives a shorter
#   picture with larger boxes on a slide. --aspect 16:9 widens the line areas so
#   the picture fills a slide of that shape. Also prints a short check list: people
#   without a main project, a main= that is not one of their clusters, clusters
#   without a category.
#   --dump-data writes the data read from the Formalizer as JSON; --data draws from
#   such a file instead of the Formalizer (for tests, or to draw an earlier state).

import os
import sys
import re
import json
import html
import shutil
import subprocess
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Look
FONT = 'Arial, Liberation Sans, Helvetica, sans-serif'
STAFF_FILL, INTERN_FILL = '#cfe2f3', '#d9ead3'
PROJECT_FILL = '#d9d9d9'
MAIN_COLOR, OTHER_COLOR = '#0000ff', '#000000'
BACKGROUND = '#f3f3f3'
CATEGORY_STYLE = {  # band fill, band border
    'Infrastructure': ('#fff2cc', '#f1c232'),
    'Community': ('#ead1dc', '#c27ba0'),
    'Education': ('#cfe2f3', '#6d9eeb'),
    'Research': ('#d9ead3', '#93c47d'),
}
OTHER_CATEGORY_STYLE = ('#eeeeee', '#999999')

# Sizes (px)
PERSON_W, PERSON_H, PERSON_PITCH = 128, 26, 34
PROJECT_W, PROJECT_LINE_H, PROJECT_GAP = 236, 18, 10
BAND_PAD, BAND_HEAD, BAND_GAP = 12, 28, 18
LINE_AREA = 300
MARGIN = 24
ALUMNI_GAP = 70


def parse_member_str(s: str) -> dict:
    fields = {}
    for pair in (s or '').split():
        if '=' in pair:
            k, v = pair.split('=', 1)
            fields[k.strip()] = v.strip()
    return fields


# ------------------------------------------------------------------ data

def read_formalizer() -> dict:
    import team_overview as to
    people, _ = to.collect_people()
    clusters = to.collect_clusters()
    return {'date': date.today().isoformat(),
            'people': [{'id': p['id'], 'name': p['name'], 'nnls': p['nnls'], 'member': p['member'],
                        'cluster_ids': p['cluster_ids']} for p in people.values()],
            'clusters': list(clusters.values())}


def prepare(data: dict) -> dict:
    clusters = {c['id']: dict(c) for c in data['clusters']}
    active, alumni = [], []
    for p in data['people']:
        p = dict(p)
        p['member'] = p['member'] if isinstance(p['member'], dict) else parse_member_str(p['member'] or '')
        p['cluster_ids'] = [c for c in p['cluster_ids'] if c in clusters]
        if p['nnls'] in (['team-interns-active'], ['team-staff']):
            p['intern'] = p['nnls'] == ['team-interns-active']
            main = p['member'].get('main')
            p['main'] = main if main in p['cluster_ids'] else None
            active.append(p)
        elif p['nnls'] == ['team-alumni'] and p['member'].get('contact') == 'yes':
            p['intern'] = 'handoff' in p['member'] or 'after' in p['member']
            p['main'] = None
            alumni.append(p)
    shown = active + alumni
    first = {p['id']: p['name'].split()[0] if p['name'] else '?' for p in shown}
    for p in shown:
        short = p['member'].get('short')
        if short:
            p['label'] = short.replace('_', ' ')
        else:
            f = first[p['id']]
            dup = sum(1 for q in shown if first[q['id']] == f) > 1
            p['label'] = f + (' ' + p['name'].split()[-1][0] + '.' if dup and len(p['name'].split()) > 1 else '')
    starts = {p['id']: p['member'].get('start', '?') for p in active}
    known = [s for s in starts.values() if re.fullmatch(r'\d{6}(\d{2})?', s)]
    newest = max((s[:6] for s in known), default=None)
    for p in active:
        p['newest'] = newest is not None and starts[p['id']][:6] == newest
    alumni.sort(key=lambda p: p['label'].lower())
    return {'clusters': clusters, 'active': active, 'alumni': alumni, 'date': data.get('date', date.today().isoformat())}


def checks(m: dict) -> list:
    out = []
    no_main = [p['label'] for p in m['active'] if not p['main'] and p['cluster_ids']]
    bad_main = [f"{p['label']} (main={p['member']['main']})" for p in m['active']
                if p['member'].get('main') and not p['main']]
    no_cl = [p['label'] for p in m['active'] if not p['cluster_ids']]
    no_cat = [c['label'] for c in m['clusters'].values() if not c.get('category')]
    empty = [c['label'] for c in m['clusters'].values()
             if not any(c['id'] in p['cluster_ids'] for p in m['active'])]
    if no_main:
        out.append('No main project: ' + ', '.join(sorted(no_main)))
    if bad_main:
        out.append('main= is not one of their clusters: ' + ', '.join(sorted(bad_main)))
    if no_cl:
        out.append('In no cluster: ' + ', '.join(sorted(no_cl)))
    if no_cat:
        out.append('Cluster without a category: ' + ', '.join(sorted(no_cat)))
    if empty:
        out.append('Cluster without active people: ' + ', '.join(sorted(empty)))
    newest = [p['label'] for p in m['active'] if p['newest']]
    out.append(f"{len(m['active'])} active people ({sum(p['intern'] for p in m['active'])} interns), "
               f"{len(m['alumni'])} connected alumni; newest: {', '.join(newest) or '-'}")
    return out


# ------------------------------------------------------------------ layout

def wrap(text: str, width_px: float, size: float, bold=False) -> list:
    per_char = size * (0.60 if bold else 0.53)
    max_chars = max(6, int(width_px / per_char))
    lines, cur = [], ''
    for w in text.split():
        if cur and len(cur) + 1 + len(w) > max_chars:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + ' ' + w).strip()
    if cur:
        lines.append(cur)
    return lines or ['']


def spaced(targets: list, pitch: float, top: float) -> list:
    """Positions as close as possible (least squares) to sorted targets, at least pitch apart, not above top."""
    t = [x - i * pitch for i, x in enumerate(targets)]
    blocks = []  # pool adjacent violators: [sum, count]
    for v in t:
        blocks.append([v, 1])
        while len(blocks) > 1 and blocks[-2][0] / blocks[-2][1] > blocks[-1][0] / blocks[-1][1]:
            s, n = blocks.pop()
            blocks[-1][0] += s
            blocks[-1][1] += n
    fit = []
    for s, n in blocks:
        fit += [s / n] * n
    y = [f + i * pitch for i, f in enumerate(fit)]
    shift = max(0.0, top - y[0]) if y else 0.0
    return [v + shift for v in y]


def split_groups(cat_keys: list, cats: dict, n: int) -> list:
    """Categories in order, cut into n contiguous groups of about equal height."""
    if n <= 1 or len(cat_keys) < 2:
        return [cat_keys]
    size = [len(cats[k]) * (PERSON_PITCH + PROJECT_GAP) + BAND_HEAD + BAND_PAD + BAND_GAP for k in cat_keys]
    best = min(range(1, len(cat_keys)), key=lambda i: max(sum(size[:i]), sum(size[i:])))
    return [cat_keys[:best], cat_keys[best:]]


def layout(m: dict, aspect=None, wide=False) -> dict:
    """tall: one column of project boxes, one column of people on each side.
    wide: the categories in two columns of project boxes, two columns of people on each side,
    and two alumni columns, for a shorter picture with larger boxes on a slide."""
    clusters, active = m['clusters'], m['active']
    cats = {}
    for c in clusters.values():
        cats.setdefault((c.get('category_order', 99), c.get('category') or 'Other'), []).append(c)
    cat_keys = sorted(cats)
    for k in cat_keys:
        cats[k].sort(key=lambda c: c['label'].lower())
    for c in clusters.values():
        c['lines'] = wrap(c['label'], PROJECT_W - 16, 15, bold=True)
        c['h'] = 12 + PROJECT_LINE_H * len(c['lines'])
    groups = split_groups(cat_keys, cats, 2 if wide else 1)
    group_of = {c['id']: gi for gi, g in enumerate(groups) for k in g for c in cats[k]}
    lanes = 2 if wide else 1

    def place_clusters(extra_gap=0.0):
        bands, bottoms = [], []
        for gi, g in enumerate(groups):
            y = MARGIN
            for k in g:
                top = y
                y += BAND_HEAD
                for c in cats[k]:
                    c['y'] = y
                    y += c['h'] + PROJECT_GAP + extra_gap
                y += BAND_PAD - PROJECT_GAP
                bands.append({'key': k, 'top': top, 'bottom': y, 'group': gi})
                y += BAND_GAP
            bottoms.append(y - BAND_GAP)
        return bands, max(bottoms)

    def center(c):
        return c['y'] + c['h'] / 2

    def target(p):
        if p['main']:
            return center(clusters[p['main']])
        if p['cluster_ids']:
            return sum(center(clusters[c]) for c in p['cluster_ids']) / len(p['cluster_ids'])
        return None

    def secondary(p):
        others = [center(clusters[c]) for c in p['cluster_ids'] if c != p['main']]
        return sum(others) / len(others) if others else target(p) or 0

    def wide_side(p):
        if p['main']:
            return 'L' if group_of[p['main']] == 0 else 'R'
        if p['cluster_ids']:
            n0 = sum(1 for c in p['cluster_ids'] if group_of[c] == 0)
            return 'L' if 2 * n0 >= len(p['cluster_ids']) else 'R'
        return None

    for it in range(4):
        bands, col_bottom = place_clusters()
        order = sorted([p for p in active if target(p) is not None], key=lambda p: (target(p), secondary(p), p['label']))
        order += sorted([p for p in active if target(p) is None], key=lambda p: p['label'])
        left, right = [], []
        for p in order:
            side = wide_side(p) if wide else None
            if side is None:  # tall: alternate, so each project has people on both sides
                side = 'L' if len(left) <= len(right) else 'R'
            (left if side == 'L' else right).append(p)
        need = max(-(-len(left) // lanes), -(-len(right) // lanes)) * PERSON_PITCH + MARGIN
        if need > col_bottom:
            n_rows = max(sum(len(cats[k]) for k in g) for g in groups)
            bands, col_bottom = place_clusters((need - col_bottom) / max(n_rows, 1))
        for col, side in ((left, 'L'), (right, 'R')):
            for lane in range(lanes):
                members = col[lane::lanes]
                tg = [(target(p) if target(p) is not None else col_bottom) - PERSON_H / 2 for p in members]
                ys = spaced(tg, PERSON_PITCH, MARGIN)
                if lanes > 1:
                    # Snap to a grid, the outer lane half a row lower, so each outer person's
                    # line can pass level through the gap between two inner boxes.
                    off, prev, snapped = MARGIN + lane * PERSON_PITCH / 2, None, []
                    for y in ys:
                        y = off + max(0, round((y - off) / PERSON_PITCH)) * PERSON_PITCH
                        if prev is not None and y < prev + PERSON_PITCH:
                            y = prev + PERSON_PITCH
                        snapped.append(y)
                        prev = y
                    ys = snapped
                for p, y in zip(members, ys):
                    p['y'], p['side'], p['lane'] = y, side, lane
        if it < 3:  # reorder clusters within each category by where their people sit
            for k in cat_keys:
                def bary(c):
                    ys = [p['y'] + PERSON_H / 2 for p in active if c['id'] in p['cluster_ids']]
                    return sum(ys) / len(ys) if ys else center(c)
                cats[k].sort(key=bary)

    al_rows = len(m['alumni'])
    alumni_bottom = 0 if wide else MARGIN + 34 + al_rows * PERSON_PITCH
    height = max([col_bottom, alumni_bottom] + [p['y'] + PERSON_H for p in active]) + MARGIN
    line_area = LINE_AREA if not wide else LINE_AREA * 2 / 3
    lane_gap, group_gap = 14, 80
    people_w = lanes * PERSON_W + (lanes - 1) * lane_gap
    proj_w = len(groups) * PROJECT_W + (len(groups) - 1) * group_gap
    alumni_w = (ALUMNI_GAP + PERSON_W) if m['alumni'] and not wide else 0
    legend_h = 70
    width = 2 * MARGIN + 2 * people_w + 2 * line_area + proj_w + alumni_w
    al_head_w = 170  # wide: the alumni go in rows under the diagram, after a "Connected Alumni:" label
    per_row = max(1, int((width - 2 * MARGIN - al_head_w + lane_gap) // (PERSON_W + lane_gap)))
    al_rows_wide = -(-len(m['alumni']) // per_row) if wide and m['alumni'] else 0
    alumni_h = al_rows_wide * PERSON_PITCH + (16 if al_rows_wide else 0)
    total_h = height + alumni_h + legend_h
    if aspect:
        want = total_h * aspect
        if want > width:
            line_area += (want - width) / 2
            width = want
    x_proj = MARGIN + people_w + line_area
    x_groups = [x_proj + gi * (PROJECT_W + group_gap) for gi in range(len(groups))]
    x_right = x_proj + proj_w + line_area
    x_alumni = x_right + people_w + ALUMNI_GAP
    for c in clusters.values():
        c['x'] = x_groups[group_of[c['id']]]
    for b in bands:
        b['x'] = x_groups[b['group']]
    for p in active:
        p.pop('via', None)
        if p['side'] == 'L':  # lane 0 is the inner one, next to the projects
            p['x'] = MARGIN + (lanes - 1 - p['lane']) * (PERSON_W + lane_gap)
            if p['lane'] > 0:
                p['via'] = MARGIN + people_w + 10
        else:
            p['x'] = x_right + p['lane'] * (PERSON_W + lane_gap)
            if p['lane'] > 0:
                p['via'] = x_right - 10
    for i, p in enumerate(m['alumni']):
        if wide:
            p['x'] = MARGIN + al_head_w + (i % per_row) * (PERSON_W + lane_gap)
            p['y'] = height + 8 + (i // per_row) * PERSON_PITCH
        else:
            p['x'], p['y'] = x_alumni, MARGIN + 34 + i * PERSON_PITCH
    return {'bands': bands, 'cats': cats, 'width': width, 'height': height + alumni_h, 'total_h': total_h,
            'x_alumni': x_alumni, 'alumni_head': (MARGIN, height + 8 + PERSON_H / 2 + 5) if wide else None}


# ------------------------------------------------------------------ SVG

def esc(s: str) -> str:
    return html.escape(s, quote=True)


def star(cx, cy, r=9) -> str:
    import math
    pts = []
    for i in range(10):
        a = -math.pi / 2 + i * math.pi / 5
        rr = r if i % 2 == 0 else r * 0.45
        pts.append(f'{cx + rr * math.cos(a):.1f},{cy + rr * math.sin(a):.1f}')
    return f'<polygon points="{" ".join(pts)}" fill="#ff0000"/>'


def person_box(p) -> str:
    fill = INTERN_FILL if p['intern'] else STAFF_FILL
    out = (f'<rect x="{p["x"]:.1f}" y="{p["y"]:.1f}" width="{PERSON_W}" height="{PERSON_H}" rx="4" fill="{fill}"/>'
           f'<text x="{p["x"] + PERSON_W / 2:.1f}" y="{p["y"] + PERSON_H / 2 + 5:.1f}" text-anchor="middle" '
           f'font-size="15">{esc(p["label"])}</text>')
    if p.get('newest'):
        out += star(p['x'] + 13, p['y'] + PERSON_H / 2, 8)
    return out


def render_svg(m: dict, L: dict) -> str:
    clusters, active = m['clusters'], m['active']
    W, H = L['width'], L['total_h']
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.0f}" height="{H:.0f}" viewBox="0 0 {W:.0f} {H:.0f}" '
         f'font-family="{FONT}">',
         f'<rect width="100%" height="100%" fill="{BACKGROUND}"/>']
    for b in L['bands']:
        name = b['key'][1]
        fill, stroke = CATEGORY_STYLE.get(name, OTHER_CATEGORY_STYLE)
        xp = b['x']
        o.append(f'<rect x="{xp - 14:.1f}" y="{b["top"]:.1f}" width="{PROJECT_W + 28}" height="{b["bottom"] - b["top"]:.1f}" '
                 f'rx="8" fill="{fill}" stroke="{stroke}" stroke-width="2"/>')
        o.append(f'<text x="{xp + PROJECT_W / 2:.1f}" y="{b["top"] + 19:.1f}" text-anchor="middle" font-size="16" '
                 f'font-weight="bold" font-style="italic">CCF {esc(name)}</text>')
    # Lines: attach points spread along each project box side, in the order of the people's height.
    ends = {}
    for p in active:
        for c in p['cluster_ids']:
            ends.setdefault((c, p['side']), []).append(p)
    attach = {}
    for (c, side), ps in ends.items():
        cl = clusters[c]
        ps.sort(key=lambda p: p['y'])
        n = len(ps)
        for i, p in enumerate(ps):
            attach[(p['id'], c)] = cl['y'] + 6 + (cl['h'] - 12) * ((i + 0.5) / n)
    for blue in (False, True):
        for p in active:
            for c in p['cluster_ids']:
                if (c == p['main']) != blue:
                    continue
                xp = clusters[c]['x']
                if p['side'] == 'L':
                    x1, x2 = p['x'] + PERSON_W, xp
                else:
                    x1, x2 = p['x'], xp + PROJECT_W
                y1, y2 = p['y'] + PERSON_H / 2, attach[(p['id'], c)]
                color, w = (MAIN_COLOR, 1.6) if blue else (OTHER_COLOR, 0.9)
                if 'via' in p:  # outer lane: level through the gap between inner boxes, then to the project
                    o.append(f'<polyline points="{x1:.1f},{y1:.1f} {p["via"]:.1f},{y1:.1f} {x2:.1f},{y2:.1f}" fill="none" '
                             f'stroke="{color}" stroke-width="{w}" stroke-linejoin="round"/>')
                else:
                    o.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{color}" stroke-width="{w}"/>')
    for c in clusters.values():
        xp = c['x']
        o.append(f'<rect x="{xp:.1f}" y="{c["y"]:.1f}" width="{PROJECT_W}" height="{c["h"]}" rx="6" fill="{PROJECT_FILL}"/>')
        for i, line in enumerate(c['lines']):
            o.append(f'<text x="{xp + PROJECT_W / 2:.1f}" y="{c["y"] + 6 + 14 + i * PROJECT_LINE_H:.1f}" text-anchor="middle" '
                     f'font-size="15" font-weight="bold">{esc(line)}</text>')
    for p in active:
        o.append(person_box(p))
    if m['alumni']:
        if L['alumni_head']:
            o.append(f'<text x="{L["alumni_head"][0]:.1f}" y="{L["alumni_head"][1]:.1f}" font-size="15">Connected Alumni:</text>')
        else:
            o.append(f'<text x="{L["x_alumni"] + PERSON_W / 2:.1f}" y="{MARGIN + 18}" text-anchor="middle" font-size="15">'
                     f'Connected Alumni:</text>')
        for p in m['alumni']:
            o.append(person_box(p))
    # Legend
    y = L['height'] + 18
    x = MARGIN
    items = []
    o.append(f'<line x1="{x}" y1="{y}" x2="{x + 40}" y2="{y}" stroke="{MAIN_COLOR}" stroke-width="2"/>'
             f'<text x="{x + 48}" y="{y + 5}" font-size="14">main project</text>')
    x += 170
    o.append(f'<line x1="{x}" y1="{y}" x2="{x + 40}" y2="{y}" stroke="{OTHER_COLOR}" stroke-width="1"/>'
             f'<text x="{x + 48}" y="{y + 5}" font-size="14">also works on</text>')
    x += 180
    for fill, label in ((STAFF_FILL, 'team member'), (INTERN_FILL, 'intern')):
        o.append(f'<rect x="{x}" y="{y - 9}" width="34" height="18" rx="3" fill="{fill}"/>'
                 f'<text x="{x + 42}" y="{y + 5}" font-size="14">{label}</text>')
        x += 150
    o.append(star(x + 9, y) + f'<text x="{x + 24}" y="{y + 5}" font-size="14">newest team member</text>')
    o.append(f'<text x="{W - MARGIN:.0f}" y="{y + 5}" text-anchor="end" font-size="12" fill="#666666">'
             f'From the Formalizer, {esc(m["date"])}</text>')
    del items
    o.append('</svg>')
    return '\n'.join(o)


def to_png(svg_path: str, png_path: str, width: int) -> str:
    if shutil.which('inkscape'):
        cmd = ['inkscape', svg_path, '--export-type=png', f'--export-filename={png_path}', f'--export-width={width}']
    elif shutil.which('convert'):
        cmd = ['convert', '-density', '192', svg_path, png_path]
    else:
        return 'no PNG: neither inkscape nor ImageMagick convert was found'
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or not os.path.exists(png_path):
        return f'no PNG: {" ".join(cmd[:1])} failed: {(r.stderr or r.stdout).strip()[:300]}'
    return ''


def main():
    import argparse
    ap = argparse.ArgumentParser(description='Draw the Team Member Activities diagram from the Formalizer.')
    ap.add_argument('-o', dest='out', default='team_activities', help='output base name (default: team_activities)')
    ap.add_argument('--aspect', help='widen to this width:height, e.g. 16:9 for a slide')
    ap.add_argument('--layout', choices=('tall', 'wide'), default='tall',
                    help='tall (default): one column of projects, one column of people per side; '
                         'wide: two columns of each, a shorter picture with larger boxes')
    ap.add_argument('--no-png', action='store_true', help='write only the SVG')
    ap.add_argument('--data', help='draw from a JSON file written by --dump-data instead of the Formalizer')
    ap.add_argument('--dump-data', help='also write the data read from the Formalizer to this JSON file')
    args = ap.parse_args()
    aspect = None
    if args.aspect:
        mt = re.fullmatch(r'(\d+(?:\.\d+)?)[:x/](\d+(?:\.\d+)?)', args.aspect)
        if not mt:
            sys.exit('--aspect must look like 16:9')
        aspect = float(mt.group(1)) / float(mt.group(2))
    if args.data:
        with open(args.data) as f:
            data = json.load(f)
    else:
        try:
            data = read_formalizer()
        except Exception as e:
            sys.exit(f'Could not read the Formalizer: {e}')
    if args.dump_data:
        with open(args.dump_data, 'w') as f:
            json.dump(data, f, indent=1)
    m = prepare(data)
    L = layout(m, aspect, wide=args.layout == 'wide')
    svg_path, png_path = args.out + '.svg', args.out + '.png'
    with open(svg_path, 'w') as f:
        f.write(render_svg(m, L))
    print(f'Wrote {svg_path} ({L["width"]:.0f} x {L["total_h"]:.0f} px)')
    if not args.no_png:
        problem = to_png(svg_path, png_path, int(L['width'] * 2))
        print(problem or f'Wrote {png_path} (2x)')
    for line in checks(m):
        print('- ' + line)


if __name__ == '__main__':
    main()
