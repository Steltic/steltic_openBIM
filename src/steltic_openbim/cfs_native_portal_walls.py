"""Walls of a portal building in the native CFS drawing set (see ``cfs_native_portal``): which members and openings belong to
which wall, their outlines, marks, counts and connections, and the elevation of an end wall."""
from collections import Counter, defaultdict
import math

from .cfs_native_designs import family_name
from .cfs_native_sheet import (ACCENT, BLUE, FILL, GREY, H, INK, MARGIN, TITLE_H, W, ascii_text, chain, draw_member, feet, level_chain, level_lines, mark_of, marks, member_corners, role,
                               rows_note)

NEAR_WALL = 24.0                                      # a member this close to a wall plane belongs to that wall (in.)
FRAMING = ('column', 'rafter', 'purlin', 'girt', 'strut', 'bridging', 'hanger_post', 'knee_brace')          # members with a place of their own on plans, frame and side elevations


def plane_of(points, pm, marked_end=False):
    """The wall plane a set of points lies in: ('end', y), ('side', x) or None. ``marked_end`` prefers an end wall at a corner."""
    ends = [(max(abs(p[1] - y) for p in points), 0 if marked_end else 1, ('end', y)) for y in (pm['y'][0], pm['y'][-1])]
    sides = [(max(abs(p[0] - x) for p in points), 1, ('side', x)) for x in pm['exterior_x']]
    near = sorted((q for q in ends + sides if q[0] <= NEAR_WALL), key=lambda q: (q[1], q[0]))
    return near[0][2] if near else None


def is_bracing(m):
    """Straps of the roof and side walls, which the plans and side elevations draw as lines."""
    return m['kind'] == 'strap' and m.get('plane') in ('wall', 'roof')


def wall_planes(package, pm):
    """Members and openings of every wall plane."""
    out = {('end', y): dict(members=[], openings=[]) for y in (pm['y'][0], pm['y'][-1])}
    out.update({('side', x): dict(members=[], openings=[]) for x in pm['exterior_x']})
    for m in package['physical']['members']:
        if m['kind'] not in FRAMING and not is_bracing(m):
            w = plane_of(m['axis'], pm, m.get('plane') == 'endwall' or m.get('frame') is not None)
            if w:
                out[w]['members'].append(m)
    for o in package['physical'].get('openings', []):
        w = plane_of(o['vertices'], pm)
        if w:
            out[w]['openings'].append(o)
    return out


def upright(m):
    return m['kind'] != 'strap' and abs(m['axis'][0][2] - m['axis'][1][2]) > 5 * math.dist(m['axis'][0][:2], m['axis'][1][:2])


def draw_openings(sh, tr, openings, axis, reg):
    for o in openings:
        s = [v[axis] for v in o['vertices']]; z = [v[2] for v in o['vertices']]; q = [tr(min(s), min(z)), tr(max(s), min(z)), tr(max(s), max(z)), tr(min(s), max(z))]
        sh.poly(q, BLUE, 0.9, dash=[6, 3]); wide = q[1][0] - q[0][0]
        for a, b in ((q[0], q[2]), (q[1], q[3])):
            sh.line(a, b, BLUE, 0.3)
            if wide < 60:
                sh.segments.append((a, b))
        t = '%s x %s' % (feet(max(s) - min(s)), feet(max(z) - min(z)))
        sh.label([((q[0][0] + q[1][0]) / 2, q[0][1] + 0.3 * (q[2][1] - q[0][1]) if wide > 90 else q[2][1] + 14)], t, 9.5, BLUE)
        reg.value(sh.number, t, dict(type='opening', id=o['id'], axis=axis)); reg.show(sh.number, [o['id']])


def draw_wall_members(sh, tr, members, model, profiles, proj, reg):
    """Outlines of the wall members, and one mark per group and row at a free place along a member."""
    mk = marks(model); tagged = set(); todo = []
    sh.segments += [tuple(tr(*proj(p)) for p in m['axis']) for m in members if m['kind'] == 'strap']
    for m in sorted(members, key=lambda m: (m['kind'] == 'strap', m['id'])):
        a, b = [proj(p) for p in m['axis']]; flat = abs(a[1] - b[1]) < 0.2 * abs(a[0] - b[0]); post = abs(a[0] - b[0]) < 0.2 * abs(a[1] - b[1]); col = ACCENT if m['kind'] == 'strap' else INK if post else BLUE
        draw_member(sh, tr, m, profiles, proj, col, 0.8, FILL if post else None)
        k = (mark_of(mk, m), (round(a[1], 1), round(a[0]) if abs(b[0] - a[0]) < 60 else None) if flat else round(a[0], 1) if post else round(a[0] + b[0]))
        if k not in tagged:
            tagged.add(k); todo.append((a, b, k[0], col, 'strap' if m['kind'] == 'strap' else 'post' if post else 'flat'))
    for a, b, t, col, how in todo:
        at = [tr(a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1])) for f in (0.5, 0.4, 0.6, 0.3, 0.7, 0.2, 0.8, 0.12, 0.88)]
        if how == 'post':
            sh.label([(c[0] + d, c[1]) for d in (-7, 14) for c in at], t, 9, INK, upright=True)
        elif how == 'flat':
            u, v = sorted((tr(*a), tr(*b)))
            sh.label([(c[0], c[1] + d) for d in (6, -12) for c in at] + [(v[0] + 20, v[1] + d) for d in (-3, 5, -11)] + [(u[0] - 20, u[1] + d) for d in (-3, 5, -11)] + [(at[0][0], at[0][1] + d) for d in (26, 36)], t, 9, col)
        else:
            sh.label([(c[0] + d, c[1] - 3) for c in at[5:] + at[:5] for d in (14, -14)], t, 9, col)
    reg.show(sh.number, [m['id'] for m in members])


def count_rows(sh, members, model, label, reg, schedule):
    """'P1: 6 x end-wall post, section, lengths' for every role and section of the given members."""
    mk = marks(model); g = defaultdict(list); out = []
    for m in members:
        g[(mark_of(mk, m), role(m), m['profile_id'])].append(m)
    for (k, r, p), ms in sorted(g.items()):
        L = [math.dist(*m['axis']) for m in ms]
        t = '%s: %d x %s, %s, length %s' % (k, len(ms), r, p, feet(min(L)) if max(L) - min(L) < 0.05 else '%s to %s' % (feet(min(L)), feet(max(L)))); out.append(t)
        sh.cells.append(dict(sheet=sh.number, schedule=schedule, record=None, text=ascii_text(t), cells=[label, r, p, str(len(ms))]))
        reg.value(sh.number, t, dict(type='count', role=r, section=p, ids=sorted(m['id'] for m in ms)))
    return out


def connection_rows(sh, package, model, ids, reg, below=None):
    """'D04: 6 x post base' for the connections of the given members; with ``below``, only those set at or under that height."""
    ref = {d['family']: d['reference'] for d in model['details']}; ids = set(ids); n = Counter(); out = []
    for c in package['physical']['connections']:
        f = c.get('assembly_instance')
        if f and ids & set(f.get('bindings', {}).values()) and (below is None or f['origin'][2] <= below):
            n[family_name(c)] += 1
    for f, k in sorted(n.items()):
        t = '%s: %d x %s' % (ref.get(f, '-'), k, f); out.append(t); reg.value(sh.number, t, dict(type='connections', family=f, members=sorted(ids), count=k, below=below))
    return out


def connection_text(sh, package, model, members, reg):
    rows = connection_rows(sh, package, model, [m['id'] for m in members], reg)
    return 'Connections of these members: %s.' % ('; '.join(rows) or reg.lack('sheet %s: connections of its members' % sh.number))


def opening_rows(sh, openings, reg):
    out = []
    for o in openings:
        z = [v[2] for v in o['vertices']]; t = 'Opening %s (%s): sill at %s, head at %s' % (o['id'], o.get('kind') or reg.lack('opening %s: kind' % o['id']), feet(min(z)), feet(max(z)))
        out.append(t); reg.value(sh.number, t, dict(type='opening_levels', id=o['id']))
    return out


def end_wall_sheets(pm):
    """[(number, title, what)] of the end walls that have framing or openings of their own."""
    out = []
    for r in (pm['frames'][0], pm['frames'][-1]):
        w = pm['walls'][('end', r['y_in'])]
        if (w['members'] or w['openings']) and all(r['y_in'] != q[2][1] for q in out):
            out.append(('S-%d' % (261 + len(out)), 'End wall elevation: frame line %d' % r['frame'], ('portal_endwall', r['y_in'], r['frame'])))
    return out


def draw_end_wall(sh, package, model, y, frame, reg):
    """One end wall with its posts, girts, headers, jambs, straps and openings, on the outline of its frame."""
    pm = model['portal']; ph = package['physical']; wall = pm['walls'][('end', y)]; profiles = {p['id']: p for p in ph['profiles']}; levels = model['levels']

    def proj(c):
        return c[0], c[2]
    line = [m for m in ph['members'] if m.get('frame') is not None and int(m['frame']) == frame and m['kind'] in ('column', 'rafter')]; xlo, xhi = pm['column_x'][0], pm['column_x'][-1]
    pts = [proj(c) for m in line + wall['members'] for c in member_corners(m, profiles)]; lo, hi = min([xlo] + [p[0] for p in pts]), max([xhi] + [p[0] for p in pts])
    tr, den = sh.view((MARGIN + 330, MARGIN + TITLE_H + 370, W - 2 * MARGIN - 660, H - 2 * MARGIN - TITLE_H - 470), ((lo, hi), (min(p[1] for p in pts), max(p[1] for p in pts)))); sh.rows[-1]['scale'] = '1:%d' % den
    level_lines(sh, tr, model, lo, hi, 250, 60)
    for m in line:
        draw_member(sh, tr, m, profiles, proj, GREY, 0.6)
    draw_openings(sh, tr, wall['openings'], 0, reg); draw_wall_members(sh, tr, wall['members'], model, profiles, proj, reg)
    base = min(l['elevation_in'] for l in levels); flat = [m for m in wall['members'] if m['kind'] != 'strap' and abs(m['axis'][0][2] - m['axis'][1][2]) < 0.5]

    def along(s, z):
        return s, z
    chain(sh, tr, along, [xlo, xhi] + [m['axis'][0][0] for m in wall['members'] if upright(m)], base, (0, -46), 'post_spacing', reg, 0)
    if wall['openings']:
        chain(sh, tr, along, [xlo, xhi] + [v for o in wall['openings'] for v in (min(p[0] for p in o['vertices']), max(p[0] for p in o['vertices']))], base, (0, -80), 'opening_setout', reg, 0)
    chain(sh, tr, along, [xlo, xhi], base, (0, -114), 'building_width', reg, 0)
    if flat:                                              # heights of girts and headers, to their centre lines
        chain(sh, tr, lambda s, z: (z, s), [base] + [m['axis'][0][2] for m in flat], lo, (-64, 0), 'member_height', reg, 2)
    level_chain(sh, tr, hi, levels)
    for i, x in enumerate(pm['column_x']):
        c = tr(x, base); sh.bubble(c[0], c[1] - 146, chr(65 + i), 13)
    g = defaultdict(list); high = []; y0 = MARGIN + TITLE_H + 190
    for m in flat:
        g[(role(m), m['profile_id'])].append(m)
    for (r, p), ms in sorted(g.items()):
        t = 'Height of %s, %s: %s (centre line).' % (r, p, ', '.join(feet(z) for z in sorted({round(m['axis'][0][2], 2) for m in ms}))); high.append(t)
        reg.value(sh.number, t, dict(type='heights', role=r, section=p, ids=sorted(m['id'] for m in ms)))
    rows_note(sh, MARGIN + 60, y0, 'END WALL AT FRAME LINE %d (looking along the building)' % frame, count_rows(sh, wall['members'], model, str(frame), reg, 'endwall_counts') or [reg.lack('end wall at frame line %d: members' % frame)], 1000)
    rows_note(sh, W / 2 + 60, y0, 'OPENINGS AND CONNECTIONS', opening_rows(sh, wall['openings'], reg) + high + [connection_text(sh, package, model, wall['members'], reg), 'Grey: columns and rafter of the frame on this line (see its frame elevation).'], 1000)


def draw_bases(sh, tr, den, package, model, reg):
    """Bases of posts and jambs on the base plan (x of the sheet along the building); returns the lines of their note."""
    pm = model['portal']; profiles = {p['id']: p for p in package['physical']['profiles']}; base = min(l['elevation_in'] for l in model['levels'])
    ms = [m for w in pm['walls'].values() for m in w['members'] if upright(m) and min(p[2] for p in m['axis']) <= base + 6.0]
    for m in ms:
        q = [(c[1], c[0]) for c in member_corners(m, profiles)]; lo = [min(p[i] for p in q) for i in (0, 1)]; hi = [max(p[i] for p in q) for i in (0, 1)]
        c = tr((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2); r = max(3.5, 36.0 / den * max(hi[0] - lo[0], hi[1] - lo[1]))
        sh.poly([(c[0] - r, c[1] - r), (c[0] + r, c[1] - r), (c[0] + r, c[1] + r), (c[0] - r, c[1] + r)], BLUE, 0.9)
    return count_rows(sh, ms, model, 'bases', reg, 'post_bases') + connection_rows(sh, package, model, [m['id'] for m in ms], reg, base + 6.0) if ms else []
