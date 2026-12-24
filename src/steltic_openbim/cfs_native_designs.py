"""Designs of the typical details in the native CFS drawing set (see ``cfs_native_pdf``).

The connections of one family can have different parts: more bolts at one frame, a thicker plate at one storey.  Here they
are sorted into designs with the same parts in number, size and material, the most frequent first.  A family with up to
EACH designs gets a sheet for every one; a family with more gets a sheet for every combination of kinds of parts.  The
connection design schedule lists every design with its places.
"""
from collections import Counter, OrderedDict
import math
import re

from .cfs_native_details import FASTENER, part_edges, part_name, part_rows
from .cfs_native_sheet import DrawingError, ascii_text, feet, level_names, line_frame, many, ranges, station

EACH, MOST, SAME = 8, 25, 0.004            # sheets per family, letters for sheet numbers, sizes closer than this (in.) are one size
KEY = 'designs'
TITLE = 'Connection design schedule: every design of each typical detail'


def raw_size(p, profiles):
    g = p['geometry']
    if g['type'] == 'box':
        return sorted(g['size'])
    if g['type'] == 'cylinder':
        return [2 * g['radius'], g['length']]
    return sorted(math.dist(a, b) for a, b in part_edges(p, profiles))


def snapper(values):
    """Value -> name of its size: neighbours closer than SAME share one."""
    out, last, name = {}, None, None
    for v in sorted(set(values)):
        if last is None or v - last > SAME:
            name = v
        out[v] = name; last = v
    return out


def spot(package, model, c, fine):
    """(word, value, noun, name) of the place of a connection: frame or bay, storey or level; then the purlin, girt or wall line.
    ``fine`` adds the position, so that no two connections share a place."""
    pd = package['design_context']['physical_design']; f = c['assembly_instance']; o = f['origin']; b = [model['members'][v] for v in f.get('bindings', {}).values() if v in model['members']]

    def one(k):
        return sorted({m[k] for m in b if m.get(k) is not None})
    if pd.get('kind') == 'portal':
        fr, by = one('frame'), one('bay'); word, value = ('frame', int(fr[0])) if len(fr) == 1 else ('bay', int(by[0])) if by else ('level', c.get('level'))
        if fine:
            return word, value, 'position', ' / '.join(feet(v) for v in (o if word != 'frame' else (o[0], o[2])))
        lines = sorted({(m['kind'] + ' line', '%s.%s' % (m['host_line'], m['line'])) for m in b if m['kind'] in ('purlin', 'girt') and m.get('host_line') is not None and m.get('line') is not None})
        return (word, value) + (lines[0] if len(lines) == 1 else (None, None))
    st, wl = one('storey'), one('wall_line'); word, value = ('storey', int(st[0])) if len(st) == 1 else ('level', c.get('level'))
    if len(wl) == 1 and wl[0] in pd['wall_lines']:
        P0, u, _n, _L = line_frame(pd['wall_lines'][wl[0]])
        return word, value, 'wall line', wl[0].split(':', 1)[-1] + (' at ' + feet(station(P0, u, o)) if fine else '')
    return word, value, 'position' if fine else None, ' / '.join(feet(v) for v in o) if fine else None


def in_order(name):
    """Sort key of a place: lengths and numbers by value, 8'-10" before 10'-0"."""
    out = []
    for text, ft, inch, a, b, whole in re.findall(r"""([^\d-]+|-(?!\d))|(-?\d+)'-(\d+)(?: (\d+)/(\d+))?"|(-?\d+)""", str(name)):
        if text:
            out.append((1, 0.0, text))
        elif whole:
            out.append((0, float(whole), ''))
        else:
            v = 12.0 * abs(int(ft)) + int(inch) + (int(a) / int(b) if a else 0.0); out.append((0, -v if ft.startswith('-') else v, ''))
    return out


def listed(noun, places):
    """Text of the places of one kind, [(name, count)]. Many positions that share two of their three coordinates name those once:
    'positions (y / height 0'-6" / 41'-9") x 2'-0", 4'-0"'."""
    def times(k):
        return ' (%d)' % k if k > 1 else ''
    split = [n.split(' / ') for n, _k in places]
    if noun == 'position' and len(places) > 3 and all(len(c) == 3 for c in split):
        free = min((0, 1), key=lambda a: len({(c[1 - a], c[2]) for c in split})); g = OrderedDict()
        for c, (_n, k) in zip(split, places):
            g.setdefault((c[1 - free], c[2]), []).append(c[free] + times(k))
        if 3 * len(g) <= len(places):
            return ', '.join('positions (%s / height %s / %s) %s %s' % ('yx'[free], a, h, 'xy'[free], ', '.join(v)) for (a, h), v in sorted(g.items(), key=lambda e: in_order(' / '.join(e[0]))))
    return '%s%s %s' % (noun, 's' if len(places) > 1 else '', ', '.join(n + times(k) for n, k in places))


def where(spots, names):
    """'frames 2 to 22: purlin lines 1.1, 1.8; frame 23: ...'"""
    g = OrderedDict(); same = OrderedDict(); out = []
    for w, v, noun, name in spots:
        g.setdefault((w, v), Counter())[(noun, name)] += 1
    for (w, v), n in sorted(g.items(), key=lambda q: (q[0][0], q[0][1])):
        same.setdefault((w, tuple(sorted(n.items(), key=lambda q: (str(q[0][0]), in_order(q[0][1]))))), []).append(v)
    for (w, n), vs in same.items():
        t = '%s%s %s' % (w, 's' if len(vs) > 1 else '', ', '.join('"%s"' % names.get(v, v) for v in vs) if w == 'level' else ranges(sorted(set(vs)))); by = OrderedDict()
        for (noun, name), k in n:
            if noun:
                by.setdefault(noun, []).append((name, k))
        out.append(t + (': ' + ', '.join(listed(noun, q) for noun, q in by.items()) if by else ''))
    return '; '.join(out)


def designs_of(package, model, det, profiles):
    """Designs of one detail, the most frequent first."""
    T = model['templates']; own = [c for c in package['physical']['connections'] if c.get('assembly_instance') and family_name(c) == det['family']]; names = level_names(package)
    raw = {t: [(p['kind'], part_name(p), raw_size(p, profiles), str(p.get('material_id'))) for p in T[t]['parts']] for t in {c['assembly_instance']['template_id'] for c in own}}
    snap = snapper(v for q in raw.values() for p in q for v in p[2])
    key = {t: tuple(sorted(Counter((k, n, tuple(snap[v] for v in s) if k in FASTENER else tuple(sorted(snap[v] for v in s)), m) for k, n, s, m in q).items())) for t, q in raw.items()}
    groups = OrderedDict(); out = []
    for c in own:
        groups.setdefault(key[c['assembly_instance']['template_id']], []).append(c)
    for k, cs in sorted(groups.items(), key=lambda q: -len(q[1])):
        use = Counter(c['assembly_instance']['template_id'] for c in cs); top = max(use.values()); rep = next(c for c in cs if use[c['assembly_instance']['template_id']] == top)
        out.append(dict(ids=[c['id'] for c in cs], representative=rep['id'], records=sorted({r for c in cs for r in c.get('design_record_ids') or []}), templates=len(use), kinds=frozenset((q[0][0], q[0][1]) for q in k), conns=cs))
    for fine in (False, True):
        for d in out:
            d['spots'] = [spot(package, model, c, fine) for c in d['conns']]
        if len(out) < 2 or max(Counter(s for d in out for s in set(d['spots'])).values()) < 2:
            break
    for i, d in enumerate(out, 1):
        d.update(no=i, of=len(out), total=len(own), places=where(d['spots'], names), coarse=where(sorted({(w, v, None, None) for w, v, _n, _m in d.pop('spots')}, key=str), names)); d.pop('conns')
    return out


def family_name(c):
    """Name of the detail a connection belongs to."""
    inst = c.get('assembly_instance')
    return c.get('family') or (inst['template_id'].rsplit('-', 1)[0] if inst else 'connection')


def sort_designs(package, model):
    """Adds to every detail of the model its designs, and to each design the sheet that shows it."""
    profiles = {p['id']: p for p in package['physical'].get('profiles', [])}
    for i, det in enumerate(model['details'], 1):
        ds = det['designs'] = designs_of(package, model, det, profiles); seen = set(); k = 0
        for d in ds:
            d['drawn'] = len(ds) <= EACH or d['kinds'] not in seen; seen.add(d['kinds'])
            if d['drawn']:
                k += 1; d['sheet'] = 'S-%d%s' % (400 + i, chr(96 + k) if k > 1 else '')
            else:
                d['sheet'] = next(q['sheet'] for q in ds if q['drawn'] and q['kinds'] == d['kinds'])
        if k > MOST:
            raise DrawingError('Detail %s would need %d sheets' % (det['reference'], k))
        if ds:
            det['representative'] = ds[0]['representative']


def schedule(package, model, reg):
    """One row for every design of the details that have more than one; the register gets all designs."""
    rows = []; by = {c['id']: c for c in package['physical']['connections']}
    for det in model['details']:
        for d in det['designs']:
            name = '%s-%d' % (det['reference'], d['no']); d['at'] = len(reg.designs)
            reg.designs.append(dict(detail=det['reference'], family=det['family'], name=name, **{k: d[k] for k in ('no', 'of', 'ids', 'sheet', 'drawn', 'representative', 'records')}))
            if d['of'] > 1:
                rows.append(dict(record=None, cells=[name, det['family'], str(len(d['ids'])), d['places'], '; '.join(part_rows(model, by[d['representative']], reg)), ', '.join(d['records']),
                                                     d['sheet'] if d['drawn'] else 'as %s, with the numbers and sizes of this row' % d['sheet']]))
    return dict(title=TITLE, headers=['Design', 'Typical detail', 'Number', 'Places (position: x / y / height, in a frame x / height)', 'Parts of one connection', 'Design records', 'Sheet'],
                widths=[95, 170, 75, 520, 640, 260, 170], rows=rows)


def title(lines, det, d):
    """Title of the sheet, with frames, bays or storeys when they fit in the two lines of the title block."""
    f = det['family'] if d['of'] == 1 else '%s, design %d of %d' % (det['family'], d['no'], d['of']); more = '%s, %s' % (f, d['coarse'])

    def fits(t):
        return len(lines('Typical detail %s: %s' % (det['reference'], t))) <= 2
    if not fits(f):
        raise DrawingError('The title of detail %s does not fit in the title block' % det['reference'])
    return more if d['of'] > 1 and fits(more) else f


def sheet_plan(model, lines):
    """[(number, title, what)] of the detail sheets. ``lines`` splits a title as the title block does."""
    out = []
    for i, det in enumerate(model['details'], 1):
        for d in [q for q in det['designs'] if q['drawn']] or [None]:
            f = title(lines, det, d) if d else det['family']; q = dict(det, family=f, design=d, **(dict(representative=d['representative'], records=d['records']) if d else {}))
            out.append((d['sheet'] if d else 'S-%d' % (400 + i), 'Typical detail %s: %s' % (det['reference'], f), ('detail', q)))
    return out


def note(det, table, reg):
    """What a detail sheet says about the design it shows."""
    d = det['design']; n = len(d['ids'])
    if d['of'] == 1:
        t = 'This design: all %s with located parts.' % many(n, 'occurrence')
    else:
        key = '' if not re.search(r'positions? [-\d]', d['places']) else ' (position: x / height)' if d['places'].startswith('frame') else ' (position: x / y / height)'
        t = 'This design (%s-%d): %d of the %d occurrences with located parts: %s.' % (det['reference'], d['no'], n, d['total'], d['places'] + key if len(d['places']) <= 420 else d['coarse'] + '; every place is in schedule %s' % table)
        t += ' All designs of this detail are in schedule %s.' % table
    if d['templates'] > 1:
        t += ' Its parts have the same number, size and material everywhere; their positions follow the place (%d arrangements, each located in the IFC model).' % d['templates']
    reg.designs[d['at']]['note'] = ascii_text(t)
    return t
