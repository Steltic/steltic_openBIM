"""Typical connection details of the native CFS drawing set (see ``cfs_native_pdf``).

Each sheet shows one located connection of the package in three views: its parts with their true outline, the members the
package names for the joint, other members and panels that touch it, and the parts with their number, size and material.
"""
from collections import Counter, OrderedDict
import math

from . import bim_assemblies
from .cfs_native_sheet import (ACCENT, BLUE, EXISTING, GREY, H, INK, MARGIN, MISSING, TITLE_H, W, DrawingError, ascii_text, cut, dc_cell, feet, inches, many, mark_of, marks, member_corners, num,
                               profile_extents, readable, role, rows_note, text_width)
from .pilots import geometry

FASTENER = ('screw', 'bolt', 'anchor_rod')
HARDWARE = FASTENER + ('washer', 'plate_washer', 'nut', 'coupler', 'take_up_device')
EDGES = ((0, 1), (1, 3), (3, 2), (2, 0), (4, 5), (5, 7), (7, 6), (6, 4), (0, 4), (1, 5), (2, 6), (3, 7))         # of a member box, by the numbers of its corners
NEAR = 1.0                                             # a member this close to a part belongs in the picture (in.)
MOST_MEMBERS = 60                                      # members drawn in one detail
LONG_RUN, FIRST = 144.0, 48.0                          # of a longer assembly only the first part of the run is drawn (in.)
VIEWS = (('ELEVATION (local x-z)', (0, 2), (MARGIN + 70, MARGIN + TITLE_H + 560, 1480, 780)),
         ('PLAN (local x-y)', (0, 1), (MARGIN + 70, MARGIN + TITLE_H + 60, 900, 420)),
         ('SECTION (local y-z)', (1, 2), (MARGIN + 1050, MARGIN + TITLE_H + 60, 500, 420)))


# ---- parts ----

def outline_edges(faces):
    """Visible edges of a closed face list: edges between coplanar faces are left out."""
    seen = {}
    for f in faces:
        n = [0.0, 0.0, 0.0]
        for p, q in zip(f, f[1:] + f[:1]):
            n = [a + b for a, b in zip(n, bim_assemblies.cross(p, q))]
        L = math.sqrt(sum(v * v for v in n)) or 1.0; n = [v / L for v in n]
        for a, b in zip(f, f[1:] + f[:1]):
            seen.setdefault(tuple(sorted((tuple(round(v, 5) for v in a), tuple(round(v, 5) for v in b)))), []).append(n)
    return [e for e, n in seen.items() if len(n) < 2 or abs(sum(a * b for a, b in zip(n[0], n[1]))) < 0.9999]


def plain_shape(g):
    """A cylinder, or a box parallel to the axes of its detail: its outline is the rectangle of its corners."""
    return g['type'] == 'cylinder' or (g['type'] == 'box' and all(max(abs(c) for c in g[k]) >= 1 - 1e-9 for k in ('x_axis', 'y_axis')))


def part_edges(p, profiles):
    """Outline edges of a part of any other shape: a cut plate, a turned box, an extruded profile, a reference line."""
    faces = geometry.part_faces(p, profiles)
    edges = outline_edges([[list(q) for q in f] for f in faces]) if faces else [e for l in geometry.part_lines(p) for e in zip(l, l[1:])]
    if not edges:
        raise DrawingError('Part %s (%s) cannot be drawn' % (p['id'], p['geometry']['type']))
    return edges


def part_points(p, profiles):
    """Points that bound a part in the local frame of its connection; a cylinder counts with its axis."""
    g = p['geometry']
    if g['type'] == 'cylinder':
        return [g['origin'], [o + a * g['length'] for o, a in zip(g['origin'], g['axis'])]]
    if not plain_shape(g):
        return [list(q) for e in part_edges(p, profiles) for q in e]
    z = bim_assemblies.cross(g['x_axis'], g['y_axis'])
    return [[g['origin'][m] + i * g['size'][0] * g['x_axis'][m] + j * g['size'][1] * g['y_axis'][m] + k * g['size'][2] * z[m] for m in range(3)] for i in (0, 1) for j in (0, 1) for k in (0, 1)]


def part_name(p):
    return (p.get('parameters') or {}).get('role') or p['kind'].replace('_', ' ')


def part_size(p):
    """Size of a part as text; a screw has the size of the package, which can differ from the modelled cylinder."""
    q = p['geometry']; more = p.get('parameters') or {}
    if q['type'] == 'box':
        return ' x '.join(inches(v) for v in sorted(q['size'], reverse=True)) + ' in.'
    if q['type'] == 'cylinder':
        s = '%s in. dia. x %s in.' % (inches(2 * q['radius']), inches(q['length']))
        return '%s (modelled %s)' % (more.get('size') or 'size ' + MISSING, s) if p['kind'] == 'screw' else s
    return '%s in. thick, outline as drawn' % inches(more['thickness_in']) if more.get('thickness_in') is not None else 'outline as drawn'


def part_rows(model, conn, reg, sheet=None):
    """Number, name, size and material of the parts of one connection, as text."""
    g = OrderedDict(); out = []
    for p in model['templates'][conn['assembly_instance']['template_id']]['parts']:
        g.setdefault((part_name(p), part_size(p), p.get('material_id')), []).append(p['id'])
    for (n, s, m), ids in g.items():
        t = '%d x %s: %s, %s' % (len(ids), n, s, m or reg.lack('%s/%s: material_id' % (conn['id'], ids[0]))); out.append(t)
        if sheet:
            reg.value(sheet, t, dict(type='parts', connection=conn['id'], ids=ids))
    return out


def part_footnotes(package, model, conn, reg, sheet):
    """What the material names of the parts stand for, and that the length of a screw is not an order length."""
    ps = model['templates'][conn['assembly_instance']['template_id']]['parts']; M = {m['id']: m for m in package['physical'].get('materials', [])}
    ids = sorted({p['material_id'] for p in ps if p.get('material_id')}); out = []
    if ids:
        out.append('Materials: ' + '; '.join('%s = %s' % (i, (M.get(i) or {}).get('specification') or reg.lack('physical.materials %s: specification' % i)) for i in ids) + '.')
        reg.value(sheet, out[0], dict(type='materials', ids=ids))
    if any(p['kind'] == 'screw' for p in ps):
        out.append('The modelled length of a screw is its length in the 3D model, not an order length.')
    return out


# ---- what stands around the parts ----

class Frame(object):
    """Local axes of a located assembly."""

    def __init__(self, inst):
        self.o = inst['origin']; self.axes = (inst['x_axis'], inst['y_axis'], bim_assemblies.cross(inst['x_axis'], inst['y_axis']))

    def local(self, p):
        return [sum((p[k] - self.o[k]) * a[k] for k in range(3)) for a in self.axes]

    def turn(self, v):
        return [sum(v[k] * a[k] for k in range(3)) for a in self.axes]

    def model(self, q):
        return [self.o[k] + sum(q[i] * self.axes[i][k] for i in range(3)) for k in range(3)]


def named(package, conn):
    """Members and panels that the package names for a connection: its bindings and the members of its joint."""
    ph = package['physical']; M = {m['id'] for m in ph['members']}; P = {p['id'] for p in ph.get('panels', [])}
    ids = [v for v in (conn['assembly_instance'].get('bindings') or {}).values() if isinstance(v, str)]
    own = {d['joint_id'] for d in ph.get('joint_dispositions', []) if conn['id'] in d.get('connection_ids', [])} | {conn.get('joint_id')}
    for j in ph['joints']:
        if j['id'] in own:
            ids += [e.get('member_id') for k in ('attachments', 'member_ends') for e in j.get(k) or []]
    return [i for i in dict.fromkeys(ids) if i in M], [i for i in dict.fromkeys(ids) if i in P]


def around(package, conn, frame, boxes, lo, hi, profiles):
    """What a detail shows beside its parts, each only when it reaches the view: (members the package names, other members within NEAR of a part, panels)."""
    members, panels = named(package, conn); keep = set(members); seen, near = [], []
    world = [[frame.model(q) for q in b] for b in boxes]; pts = [q for b in world for q in b]
    g0 = [min(p[k] for p in pts) for k in range(3)]; g1 = [max(p[k] for p in pts) for k in range(3)]
    for m in package['physical']['members']:
        a, b = m['axis']; w = max(profile_extents(profiles[m['profile_id']], profiles))
        if m['id'] in keep:
            p, q = frame.local(a), frame.local(b)
            if all(min(p[i], q[i]) - w / 2 <= hi[i] + e and max(p[i], q[i]) + w / 2 >= lo[i] - e for i, e in enumerate((6.0, 4.0, 6.0))):
                seen.append(m['id'])
            continue
        if any(min(a[k], b[k]) - w - NEAR > g1[k] or max(a[k], b[k]) + w + NEAR < g0[k] for k in range(3)):
            continue
        own = Frame(dict(origin=a, x_axis=[(q - p) / math.dist(a, b) for p, q in zip(a, b)], y_axis=m['local_y'])); C = [own.local(c) for c in member_corners(m, profiles)]
        c0 = [min(c[k] for c in C) - NEAR for k in range(3)]; c1 = [max(c[k] for c in C) + NEAR for k in range(3)]
        for box in world:
            Q = [own.local(p) for p in box]
            if all(min(q[k] for q in Q) <= c1[k] and max(q[k] for q in Q) >= c0[k] for k in range(3)):
                near.append(m['id']); break
    for p in package['physical'].get('panels', []):
        if p['id'] not in panels and len(p['vertices']) > 2:
            V = p['vertices']; t = p.get('thickness') or 0.0
            if all(min(v[k] for v in V) - t - NEAR <= g1[k] and max(v[k] for v in V) + t + NEAR >= g0[k] for k in range(3)):
                panels.append(p['id'])
    return seen, near, panels


def member_box(m, frame, profiles):
    """The eight corners of the envelope of a member in the local frame: depth and flange extents about its workline."""
    q = profiles[m['profile_id']]; d = q['dimensions']; a, b = frame.local(m['axis'][0]), frame.local(m['axis'][1]); L = math.dist(a, b) or 1.0
    y = frame.turn(m['local_y']); z = bim_assemblies.cross([(v - u) / L for u, v in zip(a, b)], y); w, h = profile_extents(q, profiles)
    if q['family'] in ('built_up', 'z', 'rhs') or 'b' not in d:
        y0, y1, z0, z1 = -w / 2.0, w / 2.0, -h / 2.0, h / 2.0
    else:                                              # an open section lies to one side of its web
        y0, y1, z0, z1 = -d.get('t', 0.0) / 2.0, d['b'] - d.get('t', 0.0) / 2.0, -d['d'] / 2.0, d['d'] / 2.0
    return [[e[k] + u * y[k] + v * z[k] for k in range(3)] for e in (a, b) for u in (y0, y1) for v in (z0, z1)]


def member_list(package, model, ids):
    """'S3: 4 x chord stud, 600S250-118' for the members beside the parts."""
    by = {m['id']: m for m in package['physical']['members']}; mk = marks(model); n = Counter((mark_of(mk, by[i]), role(by[i]), by[i]['profile_id']) for i in ids)
    return '; '.join('%s: %d x %s, %s' % (k, c, r, p) for (k, r, p), c in sorted(n.items()))


def draw_marks(sh, model, members, frame, profiles):
    """The mark of every group of members once, at a free place along a member, in the first view that shows an outline of it."""
    mk = marks(model); done = set()
    for (_title, tr, box), (_t, (i, j), _b) in zip(sh.views, VIEWS):
        inside = (box[0] + 20, box[1] + 14, box[0] + box[2] - 20, box[1] + box[3] - 14)
        for m in members:
            k = mark_of(mk, m)
            if k in done:
                continue
            cs = [tr(c[i], c[j]) for c in member_box(m, frame, profiles)]; outline = [s for s in ((cs[p], cs[q]) for p, q in EDGES) if math.dist(*s) > 1.0 and cut(s, inside)]
            if not outline:                             # its outline lies beyond this view: a mark would stand in empty space
                continue
            a, b = [tr(p[i], p[j]) for p in map(frame.local, m['axis'])]; part = cut((a, b), inside)
            if part is None:                            # the workline lies beyond the view: the mark stands at the longest piece of outline
                a, b = max(outline, key=lambda s: math.dist(*s) * (cut(s, inside)[1] - cut(s, inside)[0])); part = cut((a, b), inside)
            at = [part[0] + r * (part[1] - part[0]) for r in (0.95, 0.05, 0.85, 0.15, 0.7, 0.3, 0.5)]; done.add(k)
            sh.label([(a[0] + s * (b[0] - a[0]) + dx, a[1] + s * (b[1] - a[1]) + dy) for s in at for dx, dy in ((0, 3), (14, 0), (-14, 0), (0, -11))], k, 9, GREY, back=True)


# ---- dimension below a view ----

def extent(parts, profiles, lo, hi, cropped):
    """(from, to, text) along local x: the overall size of the plates without the screw tips, the distance between fastener axes, or None where there is no such length."""
    def say(v):
        return feet(v) if v >= 24 else '%s in.' % num(v, 2)
    if cropped:
        return lo, hi, 'first %s of the run' % say(hi - lo)
    solid = [q[0] for p in parts if p['kind'] not in HARDWARE for q in part_points(p, profiles)]
    if solid:
        return (min(solid), max(solid), say(max(solid) - min(solid)) + ' overall') if max(solid) - min(solid) > 0.005 else None
    x = [p['geometry']['origin'][0] for p in parts if p['kind'] in FASTENER and p['geometry']['type'] == 'cylinder' and abs(p['geometry']['axis'][0]) < 0.1]
    return (min(x), max(x), say(max(x) - min(x)) + ' between outer axes') if x and max(x) - min(x) > 0.005 else None


def draw_extent(sh, tr, box, span, low):
    """The dimension of ``extent`` below the parts, at the first height where its text meets no member, panel or other text."""
    u, v, t = span; a, b = (tr(u, 0.0)[0], low), (tr(v, 0.0)[0], low); size = 9; w = text_width(ascii_text(t), 'Helvetica', size) / 2.0 + 2; wide = b[0] - a[0]
    beside = wide / 2.0 + w + 4 if 2 * w > wide - 6 else 0.0; x = (a[0] + b[0]) / 2.0 + beside                    # a text wider than its dimension stands beside it
    free = [y for y in range(-22, -132, -6) if low + y > box[1] + 4] or [-22]
    y = min(free, key=lambda q: (sh.crowd((x - w, low + q + 1, x + w, low + q + 3 + size)), -q)); sh.segments.append(((a[0], low + y), (b[0], low + y)))
    sh.dim(a, b, v - u, offset=(0, y), label=t, kind='detail_extent', size=size, beside=beside)


# ---- the sheet ----

def record_text(record):
    """The fields of a design record that a detail prints. Nested fields become text; the ratio of a whole schedule says which item it belongs to."""
    d = {k: readable(v) if k in ('components', 'selection') else v for k, v in record['data'].items()}
    if d.get('selection') and str(d.get('components')).strip().rstrip('.') == str(d['selection']).strip().rstrip('.'):
        d.pop('components')                            # the same text would stand twice
    if record['table'] == 'schedules' and d.get('DC') is not None and d.get('rows'):
        hit = next((q for q in d['rows'] if q.get('DC') is not None and abs(q['DC'] - d['DC']) < 5e-4), None)
        d['limit_state'] = 'governing value of schedule %s, item %s: %s. It is the largest of the whole schedule, not a value of this detail; each item has its own row in the schedule.' % (
            d.get('id') or record['id'], '%s, %s' % (hit.get('id'), hit.get('member')) if hit else MISSING, str(d.get('limit_state') or '-').rstrip('.'))
    return d


def draw_records(sh, x, y, det, records, reg):
    shown = det['records'][:3]
    for rid in shown:
        r = records.get(rid) or dict(id=rid, table='', data={}); d = record_text(r)
        sh.text(x, y, rid, 11, BLUE, 'Helvetica-Bold'); y -= 16
        for key in ('type', 'components', 'selection', 'sheathing', 'fastener_schedule', 'design_basis', 'limit_state'):
            if d.get(key):
                y = sh.wrap(x, y, '%s: %s' % (key.replace('_', ' ').capitalize(), d[key]), 660, 10.5) - 3
        if d.get('DC') is not None:
            sh.text(x, y, 'Demand / capacity: %s' % dc_cell(d), 10.5); y -= 15
        if r['table'] == 'schedules' and d.get('rows') and d.get('DC') is not None:
            reg.value(sh.number, 'governing value of schedule %s' % (d.get('id') or rid), dict(type='governing', record=rid))
        y -= 8
    if len(det['records']) > len(shown):
        y = sh.wrap(x, y, 'and %d further design records of the same family; every occurrence carries its own record (see the schedules).' % (len(det['records']) - len(shown)), 660, 10.5, color=GREY)
    return y


def draw_part(sh, tr, den, p, i, j, profiles):
    g = p['geometry']; col = ACCENT if p['kind'] in FASTENER else INK
    if g['type'] == 'cylinder':
        a, b = part_points(p, profiles); pa, pb = tr(a[i], a[j]), tr(b[i], b[j]); r = max(1.2, g['radius'] * 72.0 / den)
        if math.dist(pa, pb) < 1.0:
            sh.c.setStrokeColor(col); sh.c.setLineWidth(0.6); sh.c.circle(pa[0], pa[1], r, stroke=1, fill=0)
        else:
            sh.line(pa, pb, col, max(0.7, 2 * r))
    elif plain_shape(g):
        q = [tr(c[i], c[j]) for c in part_points(p, profiles)]; xs = [c[0] for c in q]; ys = [c[1] for c in q]
        sh.poly([(min(xs), min(ys)), (max(xs), min(ys)), (max(xs), max(ys)), (min(xs), max(ys))], INK, 0.7)
    else:
        for a, b in part_edges(p, profiles):
            pa, pb = tr(a[i], a[j]), tr(b[i], b[j])
            if math.dist(pa, pb) > 0.3:
                sh.line(pa, pb, INK, 0.7)


def draw_detail(sh, package, model, det, number, reg):
    """One detail sheet. ``det['design']`` is the design it shows (None for an interface without located parts), ``det['note']`` what the sheet says about it."""
    ph = package['physical']; conn = next((c for c in ph['connections'] if c['id'] == det['representative']), None)
    sh.start(number, 'Typical detail %s: %s' % (det['reference'], det['family']))
    x = W - MARGIN - 700; y = H - MARGIN - 60
    sh.text(x, y, det['family'].upper(), 15, font='Helvetica-Bold'); y -= 28
    located = sum(len(d['ids']) for d in det['designs']); info = ['%s in the model%s.' % (many(det['occurrences'], 'occurrence'), ', %s with located parts in %s' % (located if located < det['occurrences'] else 'all', many(det['templates'], 'local arrangement')) if located else '')]
    if det['delegated']:
        info.append('%s: no hardware is modelled for them.' % many(det['delegated'], 'delegated interface'))
    if det['part_counts']:
        info.append('Located parts in all occurrences: ' + ', '.join('%d %s' % (n, k.replace('_', ' ')) for k, n in det['part_counts'].items()) + '.')
    for t in info:
        y = sh.wrap(x, y, t, 660, 11.5) - 5
    sh.cells.append(dict(sheet=number, schedule='detail', record=None, cells=[det['reference'], det['family'], str(det['occurrences'])] + ['%d %s' % (n, k.replace('_', ' ')) for k, n in det['part_counts'].items()]))
    y = draw_records(sh, x, y - 10, det, {r['id']: r for r in package.get('design_records', [])}, reg)
    if conn is None or not conn.get('assembly_instance'):
        items = {str(r['data'].get('id')) for r in package.get('design_records', []) if r['id'] in det['records']}       # an item can have a row in more than one table, for example its forces in the table of delegated design
        on = sorted({c['sheet'] for c in sh.cells if c.get('record') and (c['record'] in det['records'] or str((c['cells'] or [''])[0]) in items)})
        t = 'Delegated interface: geometry and anchorage by the responsible party named in the design; demands are %s.' % ('on sheet%s %s' % ('s' if len(on) > 1 else '', ', '.join(on)) if on else reg.lack('%s: a schedule with its records' % det['family']))
        if on and all(dc_cell(r['data']) == EXISTING for r in package.get('design_records', []) if r['id'] in det['records']):
            t = 'Existing connection, not in the scope of this design: no hardware is modelled. Its record is on sheet%s %s.' % ('s' if len(on) > 1 else '', ', '.join(on))
        sh.wrap(MARGIN + 80, H - 300, t, 1300, 16, color=ACCENT); reg.value(number, t, dict(type='record_sheets', records=det['records']))
        return
    inst = conn['assembly_instance']; tpl = model['templates'][inst['template_id']]; profiles = {p['id']: p for p in ph['profiles']}; members = {m['id']: m for m in ph['members']}; frame = Frame(inst)
    every = tpl['parts']; pts = [q for p in every for q in part_points(p, profiles)]; lo = [min(p[i] for p in pts) for i in range(3)]; hi = [max(p[i] for p in pts) for i in range(3)]
    cropped = hi[0] - lo[0] > LONG_RUN; parts = every
    if cropped:
        hi[0] = lo[0] + FIRST; parts = [p for p in every if all(lo[0] - 0.01 <= q[0] <= hi[0] + 0.01 for q in part_points(p, profiles))]
    own, near, panels = around(package, conn, frame, [part_points(p, profiles) for p in parts], lo, hi, profiles)
    own, near = own[:MOST_MEMBERS], near[:max(0, MOST_MEMBERS - len(own))]; span = extent(every, profiles, lo[0], hi[0], cropped)
    planes = {p['id']: [frame.local(v) for v in p['vertices']] for p in ph.get('panels', []) if p['id'] in panels}
    for title, (i, j), box in VIEWS:
        pad = 0.08 * max(hi[i] - lo[i], hi[j] - lo[j], 4.0) + 1.0
        tr, den = sh.view(box, ((lo[i] - pad, hi[i] + pad), (lo[j] - pad, hi[j] + pad)), title)
        sh.c.saveState(); cp = sh.c.beginPath(); cp.rect(*box); sh.c.clipPath(cp, stroke=0)
        for m in (members[v] for v in own + near):
            cs = [tr(c[i], c[j]) for c in member_box(m, frame, profiles)]
            for q0, q1 in EDGES:
                sh.line(cs[q0], cs[q1], GREY, 0.35); sh.keep_off(cs[q0], cs[q1])
        for P in planes.values():                      # the declared plane only: the package does not say which face of the panel it is
            for a, b in zip(P, P[1:] + P[:1]):
                sh.line(tr(a[i], a[j]), tr(b[i], b[j]), GREY, 0.5, [6, 3]); sh.keep_off(tr(a[i], a[j]), tr(b[i], b[j]))
        sh.c.restoreState()
        for p in parts:
            draw_part(sh, tr, den, p, i, j, profiles)
        if i == 0 and span:
            draw_extent(sh, tr, box, span, tr(lo[0], lo[j])[1])
    draw_marks(sh, model, [members[v] for v in own + near], frame, profiles)
    grey = 'Grey outlines: envelopes of the members of this joint%s%s. Accent marks are the located fasteners.' % (
        ' and of other members within %d in. of the parts' % NEAR if near else '', '; dashed lines: planes of the panels as declared, without thickness' if panels else '')
    sh.wrap(MARGIN + 70, MARGIN + TITLE_H + 34, 'Basis: %s. Representative occurrence: %s%s. %s' % (tpl['basis'].rstrip('.'), conn['id'], '; the first %d ft of the run is shown' % (FIRST / 12) if cropped else '', grey), 1480, 10.5, color=GREY)
    y = sh.wrap(x, y - 14, det['note'], 660, 11, color=BLUE) - 14
    y = rows_note(sh, x, y, 'PARTS OF THE DESIGN DRAWN (an angle is listed as its two legs)', part_rows(model, conn, reg, number), 660, 10.5, 14); lines = part_footnotes(package, model, conn, reg, number)
    for ids, head, mine in ((own, 'Members of this joint in the picture: ', True), (near, 'Other members within %d in. of the parts, not named by the joint: ' % NEAR, False)):
        if ids:
            lines.append(head + member_list(package, model, ids) + '.'); reg.value(number, lines[-1], dict(type='beside', connection=conn['id'], named=mine, ids=ids))
    for t in lines:
        y = sh.wrap(x, y - 6, t, 660, 10, color=GREY)
    if y < MARGIN + TITLE_H + 10:
        raise DrawingError('Sheet %s has no room for the notes under its list of parts' % number)
