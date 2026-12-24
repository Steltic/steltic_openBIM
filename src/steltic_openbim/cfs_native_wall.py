"""Wall-framed buildings of the native CFS drawing set (see ``cfs_native_pdf``): plans, wall and post-line elevations, building sections.

The module offers the functions that ``cfs_native_pdf`` calls for every building type: ``building_model`` fills in what the
sheets show, ``sheet_plan`` lists the sheets S-100 to S-299, ``draw`` draws one of them and ``schedules`` gives the tables.

A wall line may start above the lowest level (a stepped base), and several wall lines may stand on one axis.  A member that
runs over two of them is recorded for one line only; it is cut where the lines meet and drawn on both elevations.  Members
that belong to no wall line are drawn on the plan of their level.  A member that fits neither stops the drawing set.
"""
from collections import Counter, OrderedDict, defaultdict
import math
import re

from .cfs_native_sheet import (ACCENT, BLUE, FILL, GREY, H, INK, LIGHT, MARGIN, TITLE_H, W, DrawingError, chain, clip, draw_member, feet, frac_dia, inches, level_lines, line_frame, mark_of, marks,
                               member_corners, num, profile_extents, ranges, role, specification, station, text_width, with_thickness)
from .cfs_native_wall_schedules import PANEL_KEY, faces_text, loose_panels, panel_level, schedules, strap_text, wall_type_key  # noqa: F401 -- schedules is part of the interface

GREEN, VIOLET = '#1f7a4d', '#6b3fa0'                          # members and wall lines added to a view; panels outside walls and decks
ON_ELEVATION = ('stud', 'bottom_track', 'top_track', 'header', 'tie_rod', 'strap')      # drawn on their workline; all others with their outline
IN_ONE_LINE = ('stud', 'strap', 'tie_rod')                    # these never run over two wall lines
SECTION_DEPTH = 24.0                                          # a building section shows the members from the cut to this depth behind it (in.)
SAME_AXIS, ON_LEVEL = 1.0, 0.25                               # wall lines this close stand on one axis; a track axis this close to a level stands on it (in.)
PLANS, EXTRA_PLANS, ELEVATIONS, SECTIONS, POST_LINES, SCHEDULES = 100, 150, 200, 270, 280, 300       # a range of sheet numbers ends where the next one starts


# ------------------------------------------------------------------------------------------
# what the sheets show
# ------------------------------------------------------------------------------------------

def building_model(package, model):
    """Fills in wall types, wall lines with their members, panels and openings, framed areas, post lines and the members of each level."""
    pd, ph = package['design_context']['physical_design'], package['physical']
    marked = _wall_types(pd, model)
    by_line, panels, openings = defaultdict(list), defaultdict(list), defaultdict(list)
    for found, items in ((by_line, ph['members']), (panels, ph['panels']), (openings, ph.get('openings', []))):
        for item in items:
            if item.get('wall_line'):
                found[item['wall_line']].append(item)
    for key, line in pd.get('wall_lines', {}).items():
        model['wall_lines'][key] = _wall_line(key, line, by_line.get(key, []), panels.get(key, []), openings.get(key, []), marked, model['levels'])
    _elevation_members(pd, ph['members'], model)
    _framed_areas(pd, ph['members'], model)
    _post_lines(ph['members'], model)
    _level_members(ph['members'], model)
    model['loose_panels'] = loose_panels(package)
    model['plan_of_level'] = {l['level']: 'S-%d' % (PLANS + min(max(l['level'], 0), _storeys(model))) for l in model['levels']}


def _storeys(model):
    return max(max(w['stories']) for w in model['wall_lines'].values())


def _wall_types(pd, model):
    """Shear wall types, strongest schedule first, and strap-braced bay types.  Gives the mark of every type key."""
    used = {}
    for key, line in pd.get('wall_lines', {}).items():
        for ks, st in line['stories'].items():
            k = wall_type_key(st)
            if k is not None:
                used.setdefault(k, []).append((key, int(ks)))
    marked = {}
    for i, k in enumerate(sorted([k for k in used if k[0] == 'S'], key=lambda k: (-k[3], k[4], -k[2], k[1])), 1):
        marked[k] = 'SW%d' % i
        model['wall_types'].append(dict(mark=marked[k], sheathing_material=k[1], thickness_in=k[2], faces=k[3], edge_in=k[4], field_in=k[5], screw=k[6], stud=k[7], track=k[8], used=sorted(set(used[k]))))
    model['strap_types'] = []
    for i, k in enumerate(sorted([k for k in used if k[0] == 'B'], key=lambda k: (-k[4] * k[2] * k[3], k[1])), 1):
        marked[k] = 'SB%d' % i
        model['strap_types'].append(dict(mark=marked[k], material=k[1], width_in=k[2], t_in=k[3], faces=k[4], n_strap=k[5], screw=k[6], n_gusset=k[7], gusset_t_in=k[8], track=k[9], used=sorted(set(used[k]))))
    return marked


def _wall_line(key, line, members, panels, openings, marked, levels):
    """One wall line with its braced segments and openings.  Its members follow in ``_elevation_members``."""
    P0, u, _n, L = line_frame(line)

    def extent(item):
        ss, zz = [station(P0, u, v) for v in item['vertices']], [v[2] for v in item['vertices']]
        return dict(s0=min(ss), s1=max(ss), z0=min(zz), z1=max(zz))
    segs = [dict(extent(p), id=p['id'], storey=p['storey'], face=p.get('face'), segment=p.get('segment'), type=marked[wall_type_key(line['stories'][str(p['storey'])])], thickness=p['thickness'],
                 records=p.get('design_record_ids', [])) for p in panels]
    bays = defaultdict(list)
    for m in members:
        if m['kind'] == 'strap':
            bays[(m['storey'], m.get('segment'))].append(m)
    for (k, si), ms in sorted(bays.items()):
        st = line['stories'][str(k)]
        a, b = st['segments_ft'][si - 1]
        zz = [v[2] for m in ms for v in m['axis']]
        segs.append(dict(id='bay:%s:S%d:G%d' % (key, k, si), storey=k, face='+', segment=si, s0=a * 12.0 - line['start_ft'] * 12.0, s1=b * 12.0 - line['start_ft'] * 12.0, z0=min(zz), z1=max(zz),
                         type=marked[wall_type_key(st)], strap=True, straps=sorted(m['id'] for m in ms), records=sorted({r for m in ms for r in m.get('design_record_ids', [])}),
                         diagonals=[(station(P0, u, m['axis'][0]), m['axis'][0][2], station(P0, u, m['axis'][1]), m['axis'][1][2]) for m in ms if m.get('face') == '+']))
    stories = {int(k): v for k, v in line['stories'].items()}
    tracks = [e[2] for m in members if m['kind'] == 'bottom_track' for e in m['axis']]            # rods run on into the foundation and do not count
    base = min(tracks) if tracks else levels[min(stories) - 1]['elevation_in']
    level = next((l for l in levels if abs(l['elevation_in'] - base) <= ON_LEVEL), None); base = level['elevation_in'] if level else base      # the axis of a track lies half its thickness above the level
    return dict(key=key, label=key.split(':', 1)[1], direction=line['direction'], pos_in=line['pos_ft'] * 12.0, start_in=line['start_ft'] * 12.0, length_in=L, analysis_line=line.get('analysis_line'),
                grid=line.get('grid', True), members=[], others=[], shared={}, panels=segs, openings=[dict(extent(o), id=o['id'], storey=o.get('storey'), kind=o.get('kind')) for o in openings],
                stories=stories, first=min(stories), base_in=base, has_track=bool(tracks), base_level=str(level['name']) if level else None)


def neighbours(model, key):
    """The wall lines on one axis with this one, each with the stretch of the axis it covers.  Two lines that meet share the point half way
    between them; the outer ends are open.  Empty when the line stands alone or when the lines lie beside or above one another."""
    w = model['wall_lines'][key]
    row = sorted((v for v in model['wall_lines'].values() if v['direction'] == w['direction'] and abs(v['pos_in'] - w['pos_in']) < SAME_AXIS), key=lambda v: v['start_in'])
    if len(row) < 2 or any(b['start_in'] < a['start_in'] + a['length_in'] - SAME_AXIS for a, b in zip(row, row[1:])):
        return []
    ends = [-math.inf] + [(a['start_in'] + a['length_in'] + b['start_in']) / 2.0 for a, b in zip(row, row[1:])] + [math.inf]
    return [(v['key'], lo, hi) for v, lo, hi in zip(row, ends, ends[1:])]


def _elevation_members(pd, members, model):
    """Gives every member of a wall line to the elevations on which it lies."""
    row_of = {key: neighbours(model, key) for key in model['wall_lines']}
    for m in members:
        home = m.get('wall_line')
        if home not in model['wall_lines']:
            continue
        pieces, k = {home: m}, 0 if model['wall_lines'][home]['direction'] == 'X' else 1
        if row_of[home] and m['kind'] not in IN_ONE_LINE:
            run = abs(m['axis'][1][k] - m['axis'][0][k]); cut = [(key, clip(m, k, lo, hi)) for key, lo, hi in row_of[home]]
            pieces = {key: q for key, q in cut if q and (run <= 1.0 or abs(q['axis'][1][k] - q['axis'][0][k]) > 1.0)} or pieces
        for key, q in pieces.items():
            wl = model['wall_lines'][key]
            if len(pieces) > 1:
                wl['shared'][m['id']] = sorted(set(pieces) - {key})
            if m['kind'] not in ON_ELEVATION:
                wl['others'].append(q)
                continue
            P0, u, _n, _L = line_frame(pd['wall_lines'][key]); a, b = q['axis']
            wl['members'].append(dict(id=m['id'], kind=m['kind'], role=m.get('role'), storey=m.get('storey'), profile=m['profile_id'], material=m['material_id'],
                                      s0=station(P0, u, a), s1=station(P0, u, b), z0=a[2], z1=b[2], records=m.get('design_record_ids', [])))


def _framed_areas(pd, members, model):
    """The floor and roof entries, several of them possibly on one level.  Every joist goes to the entry whose zone it lies in."""
    areas = [dict(level=f['level'], kind=f.get('kind', 'floor'), zones=f['zones'], sheathing=f['sheathing'], joists=[]) for f in pd.get('floors') or []]
    for m in members:
        if m['kind'] != 'joist':
            continue
        c = [(p + q) / 24.0 for p, q in zip(*m['axis'])]; fits = []
        for i, f in enumerate(areas):
            for z in f['zones'] if f['level'] == m.get('level') else ():
                if z['id'] == m.get('zone'):
                    fits.append((math.hypot(max(z['x_ft'][0] - c[0], 0.0, c[0] - z['x_ft'][1]), max(z['y_ft'][0] - c[1], 0.0, c[1] - z['y_ft'][1])), i))
        if not fits:
            raise DrawingError('Joist %s (level %s, zone %s) belongs to no floor or roof entry, so no plan would show it' % (m['id'], m.get('level'), m.get('zone')))
        areas[min(fits)[1]]['joists'].append(dict(id=m['id'], zone=m.get('zone'), axis=m['axis'], profile=m['profile_id'], role=role(m)))
    model['floors'] = areas


def _post_lines(members, model):
    """Open post-and-beam lines (platforms): posts and beams grouped by their post line."""
    lines = OrderedDict()
    for m in members:
        if m['kind'] in ('post', 'beam') and m.get('post_line'):
            pl = lines.setdefault(m['post_line'], dict(id=m['post_line'], posts=[], beams=[]))
            pl['posts' if m['kind'] == 'post' else 'beams'].append(dict(id=m['id'], axis=m['axis'], profile=m['profile_id']))
    for pl in lines.values():
        pts = [q['axis'][0] for q in pl['posts']]
        pl['direction'] = 'X' if (max(p[0] for p in pts) - min(p[0] for p in pts)) >= (max(p[1] for p in pts) - min(p[1] for p in pts)) else 'Y'
        i = 0 if pl['direction'] == 'X' else 1
        pl.update(pos_in=pts[0][1 - i], stations=sorted(p[i] for p in pts), post_top_in=max(q['axis'][1][2] for q in pl['posts']), label=pl['id'].split(':')[-1])
    model['post_lines'] = list(lines.values())


def _level_members(members, model):
    """Members that belong to no wall line, joist zone or post line, by the level whose plan shows them."""
    model['level_members'] = defaultdict(list); lost = []; top = _storeys(model)
    for m in members:
        if m.get('wall_line') in model['wall_lines'] or m['kind'] == 'joist' or (m['kind'] in ('post', 'beam') and m.get('post_line')):
            continue
        if isinstance(m.get('level'), int) and m['level'] >= 0:
            model['level_members'][min(m['level'], top)].append(m)                 # above the top storey: on the uppermost plan
        else:
            lost.append(m)
    if lost:
        raise DrawingError('%d members name neither a wall line nor a level, so no sheet would show them: %s' % (len(lost), ', '.join('%s (%s)' % (m['id'], role(m)) for m in lost[:12])))


# ------------------------------------------------------------------------------------------
# the list of sheets
# ------------------------------------------------------------------------------------------

def sheet_plan(package, model, register):
    """[(number, title, what)] of the sheets S-100 to S-299; the first entry of ``what`` names the kind of sheet."""
    top = _storeys(model); names = {l['level']: str(l['name']) for l in model['levels']}; areas = defaultdict(list)
    for f in model['floors']:
        if not 1 <= f['level'] <= top:
            raise DrawingError('The floor or roof entry at level %s has no storey below it, so no plan would show it' % f['level'])
        areas[f['level']].append(f)
    stepped = any(w['first'] > 1 for w in model['wall_lines'].values())
    plan = [('S-%d' % PLANS, 'Foundation plan with the lowest storey of every wall line' if stepped else 'Foundation and storey 1 wall plan', ('plan', 1, None, 0))]; extra = []
    for k in range(1, top + 1):
        for i, f in enumerate(areas.get(k) or [None]):
            name = names.get(k) or register.lack('reference_system.levels: name of level %d' % k)
            title = 'Roof' if f and f['kind'] == 'roof' else name + ('' if re.search(r'\b(floor|roof|deck|podium)\b', name, re.I) else ' floor')
            title += ' framing plan on storey %d walls' % k + (' (area %d)' % (i + 1) if len(areas.get(k, [])) > 1 else '')
            if i:
                extra.append(('S-%d' % (EXTRA_PLANS + 1 + len(extra)), title, ('plan', k, f, None)))
            else:
                plan.append(('S-%d' % (PLANS + k), title, ('plan', k, f, k)))
    for used, room, what in ((top, EXTRA_PLANS - PLANS, 'storeys'), (len(extra), ELEVATIONS - EXTRA_PLANS, 'framed areas on one level'), (len(model['wall_lines']), SECTIONS - ELEVATIONS, 'wall lines'), (len(model['post_lines']), SCHEDULES - POST_LINES, 'post lines')):
        if used >= room:
            raise DrawingError('%d %s, and sheet numbers for %d' % (used, what, room - 1))
    plan += extra
    plan += [(elevation_number(model, key), 'Wall elevation: line %s' % wl['label'], ('elevation', wl)) for key, wl in model['wall_lines'].items()]
    plan += [('S-%d' % (SECTIONS + i), 'Building section %s-%s: looking along %s' % (n, n, 'XY'[k]), ('section', n, k, c)) for i, (n, k, c) in enumerate(section_cuts(model), 1)]
    plan += [('S-%d' % (POST_LINES + i), 'Post line elevation: line %s' % pl['label'], ('post_line', pl)) for i, pl in enumerate(model['post_lines'], 1)]
    return plan


def elevation_number(model, key):
    return 'S-%d' % (ELEVATIONS + 1 + list(model['wall_lines']).index(key))


def draw(sh, package, model, number, title, what, register):
    """Draws one sheet of ``sheet_plan``; the sheet is already started."""
    if what[0] == 'plan':
        draw_plan(sh, package, model, number, what[1], what[2], what[3], register)
    elif what[0] == 'elevation':
        draw_elevation(sh, package, model, what[1], number, register)
    elif what[0] == 'section':
        draw_section(sh, package, model, what[1], what[2], what[3], register)
    elif what[0] == 'post_line':
        draw_post_line(sh, package, model, what[1], number, register)
    else:
        raise DrawingError('Unknown wall sheet ' + str(what[0]))


# ------------------------------------------------------------------------------------------
# lists beside a view
# ------------------------------------------------------------------------------------------

def columns_of(sh, rows, width, n, gap=24.0, size=9.5, leading=12.0):
    """Splits rows, in their order, over n columns of about equal height: (column width, columns, height)."""
    w = (width - gap * (n - 1)) / n; heights = [len(sh.lines(t, w, size)) * leading + 1 for t in rows]; target = max([sum(heights) / n] + heights)
    while True:
        cols, left = [[]], target
        for t, h in zip(rows, heights):
            if cols[-1] and h > left + 0.01:
                cols.append([]); left = target
            cols[-1].append(t); left -= h
        if len(cols) <= n:
            return w, cols, target
        target += leading


def lists_height(sh, lists, width, n):
    """Height of titled lists set one below the other, each in n columns."""
    return sum(28 + columns_of(sh, rows, width, n)[2] for _title, rows in lists if rows)


def draw_lists(sh, x, y, lists, width, n, color=INK):
    for title, rows in lists:
        if rows:
            w, cols, height = columns_of(sh, rows, width, n)
            sh.text(x, y - 9, title, 11, color, 'Helvetica-Bold')
            for i, col in enumerate(cols):
                v = y - 25
                for t in col:
                    v = sh.wrap(x + i * (w + 24.0), v, t, w, 9.5, 12) - 1
            y -= 28 + height


def count_rows(sh, members, model, label, register, schedule):
    """'P1: 6 x block, section, length ...' for every role and section of the given members."""
    mk = marks(model); groups = defaultdict(list); out = []
    for m in members:
        groups[(mark_of(mk, m), role(m), m['profile_id'])].append(m)
    for (mark, r, p), ms in sorted(groups.items()):
        lengths = [math.dist(*m['axis']) for m in ms]; low, high = feet(min(lengths)), feet(max(lengths))
        t = '%s: %d x %s, %s, length %s' % (mark, len(ms), r, p, low if low == high else '%s to %s' % (low, high)); out.append(t)
        sh.cells.append(dict(sheet=sh.number, schedule=schedule, record=None, text=t, cells=[label, r, p, str(len(ms))]))
        register.value(sh.number, t, dict(type='count', role=r, section=p, ids=sorted(m['id'] for m in ms)))
    return out


def draw_others(sh, tr, model, members, profiles, proj):
    """Outlines of members beside the main content of a view.  Gives their boxes on paper by mark."""
    mk = marks(model); boxes = OrderedDict()
    for m in members:
        q = [tr(*p) for p in draw_member(sh, tr, m, profiles, proj, GREEN, 0.6)]; sh.segments.append(tuple(tr(*proj(p)) for p in m['axis']))
        boxes.setdefault(mark_of(mk, m), []).append((min(p[0] for p in q), min(p[1] for p in q), max(p[0] for p in q), max(p[1] for p in q)))
    return boxes


def label_others(sh, boxes):
    """Writes every mark once, at the member where it hides least."""
    for mark, found in boxes.items():
        spots = []
        for x0, y0, x1, y1 in found[:12]:
            inside = [(y0 + y1) / 2 - 3] if y1 - y0 > 14 and x1 - x0 > 26 else []
            spots += [(x0 + f * (x1 - x0), y) for f in (0.5, 0.3, 0.7, 0.1, 0.9) for y in inside + [y1 + 3, y0 - 10]] + [(x1 + 14, (y0 + y1) / 2 - 3), (x0 - 14, (y0 + y1) / 2 - 3)]
        sh.label(spots, mark, 8.5, GREEN, back=True)


# ------------------------------------------------------------------------------------------
# plans
# ------------------------------------------------------------------------------------------

def plan_bounds(model):
    xs, ys = [], []
    for wl in model['wall_lines'].values():
        if wl['direction'] == 'X':
            xs += [wl['start_in'], wl['start_in'] + wl['length_in']]; ys.append(wl['pos_in'])
        else:
            ys += [wl['start_in'], wl['start_in'] + wl['length_in']]; xs.append(wl['pos_in'])
    for pl in model.get('post_lines', []):
        (xs if pl['direction'] == 'X' else ys).extend(pl['stations']); (ys if pl['direction'] == 'X' else xs).append(pl['pos_in'])
    return (min(xs), max(xs)), (min(ys), max(ys))


def draw_plan(sh, package, model, number, storey, floor, level, register):
    """Plan of the walls of one storey.  ``floor``: the framed area on them, with its joists.  ``level``: the level whose members and panels outside
    walls and joist zones stand on this sheet (0 = foundation plan, None = a further area of a level that has a sheet already)."""
    foundation = level == 0; profiles = {p['id']: p for p in package['physical']['profiles']}
    others = model['level_members'].get(level, []) if level is not None else []
    panels = OrderedDict((k, p) for k, p in model['loose_panels'].items() if model['plan_of_level'].get(panel_level(package, p)) == number)
    lists = [('OTHER MEMBERS ON THIS LEVEL (green)', count_rows(sh, others, model, number, register, 'plan_members'))]; list_width = W - 2 * MARGIN - 740
    strip = lists_height(sh, lists, list_width, 3); foot = max(150, strip + (92 if model['post_lines'] else 40)) if strip else 150
    bx, by = plan_bounds(model)
    tr, den = sh.view((MARGIN + 190, MARGIN + TITLE_H + foot, W - 2 * MARGIN - 820, H - 2 * MARGIN - TITLE_H - 170 - foot), (bx, by))
    sh.rows[-1]['scale'] = '1:%d' % den
    if floor:
        for j in floor['joists']:
            a, b = j['axis']; sh.line(tr(a[0], a[1]), tr(b[0], b[1]), LIGHT, 0.25)
        register.show(number, [j['id'] for j in floor['joists']])
    boxes = draw_others(sh, tr, model, others, profiles, lambda c: (c[0], c[1])); register.show(number, [m['id'] for m in others])
    labels = []                                                                    # written last, where they hide nothing
    for wl in model['wall_lines'].values():
        higher = wl['first'] > storey
        if storey in wl['stories'] or higher:
            labels += _plan_wall(sh, tr, wl, wl['first'] if higher and foundation else None if higher else storey, higher)
    posts = _plan_posts(sh, model, tr, by, floor, number) if model['post_lines'] else None
    if floor:
        labels = draw_zones(sh, tr, floor, register) + labels
    for args, options in labels:
        sh.label(*args, **options)
    draw_panels(sh, tr, panels, level, register)
    label_others(sh, boxes)
    _plan_dimensions(sh, model, tr, bx, by)
    draw_lists(sh, MARGIN + 40, MARGIN + TITLE_H + strip + 4, lists, list_width, 3, GREEN)
    y = _plan_legend(sh, package, model, storey, floor, posts)
    _plan_notes(sh, y, plan_notes(sh, package, model, storey, floor, foundation, panels, others, register))


def _plan_wall(sh, tr, wl, storey, higher):
    """One wall line.  ``storey``: the storey whose segments, rods and openings are shown, None for the line alone.  Gives its labels."""
    across = wl['direction'] == 'X'; P = (lambda s: tr(wl['start_in'] + s, wl['pos_in'])) if across else (lambda s: tr(wl['pos_in'], wl['start_in'] + s)); a, b = P(0), P(wl['length_in']); labels = []
    sh.line(a, b, GREEN if higher else INK, 1.3 if higher else 1.5, [9, 5] if higher else None); sh.segments.append((a, b))
    if higher:
        along = (0.5, 0.35, 0.65, 0.2, 0.8, 0.1, 0.9)
        spots = [(a[0] + f * (b[0] - a[0]), a[1] + d) for d in (8, -16, 20, -28) for f in along] if across else [(a[0] + d, a[1] + f * (b[1] - a[1])) for d in (-8, 16, -20, 28) for f in along]
        labels.append(((spots, '%s: base %s' % (wl['label'], feet(wl['base_in'])), 9, GREEN), dict(upright=not across)))
    for pn in wl['panels']:
        if pn['storey'] != storey or pn.get('face') != '+':
            continue
        p, q = P(pn['s0']), P(pn['s1']); w = 4.2; mid = ((p[0] + q[0]) / 2.0, (p[1] + q[1]) / 2.0); along = (0.0, 0.2, -0.2, 0.35, -0.35)
        ring = [(p[0], p[1] - w), (q[0], q[1] - w), (q[0], q[1] + w), (p[0], p[1] + w)] if across else [(p[0] - w, p[1]), (q[0] - w, q[1]), (q[0] + w, q[1]), (p[0] + w, p[1])]
        sh.poly(ring, ACCENT, 0.6, fill=None if higher else ACCENT); sh.segments += list(zip(ring, ring[1:] + ring[:1]))
        spots = [(mid[0] + f * (q[0] - p[0]), mid[1] + d) for d in (8, -14) for f in along] if across else [(mid[0] + d, mid[1] - 3 + f * (q[1] - p[1])) for d in (18, -18) for f in along]
        labels.append(((spots, pn['type'], 8.5, ACCENT), {}))
    for m in wl['members']:
        if m['kind'] == 'tie_rod' and m['storey'] == storey:
            _rod_mark(sh, P(m['s0']))
    for o in wl['openings']:
        if o['storey'] == storey:
            p, q = P(o['s0']), P(o['s1']); sh.line(p, q, '#ffffff', 2.4); sh.line(p, q, BLUE, 0.8, [3, 2])
    return labels


def _rod_mark(sh, p):
    sh.c.setStrokeColor(INK); sh.c.setFillColor('#ffffff'); sh.c.setLineWidth(0.7); sh.c.circle(p[0], p[1], 2.6, stroke=1, fill=1)


def _plan_posts(sh, model, tr, by, floor, number):
    """Posts and beams of the open post lines.  Gives their count in words."""
    lines = model['post_lines']; sections = lambda what: ', '.join(sorted({q['profile'] for pl in lines for q in pl[what]})); count = lambda what: sum(len(pl[what]) for pl in lines)
    for pl in lines:
        for bm in pl['beams'] if floor else ():
            a, b = bm['axis']; sh.line(tr(a[0], a[1]), tr(b[0], b[1]), BLUE, 2.2)
        for s in pl['stations']:
            c = tr(s, pl['pos_in']) if pl['direction'] == 'X' else tr(pl['pos_in'], s)
            sh.poly([(c[0] - 4.5, c[1] - 4.5), (c[0] + 4.5, c[1] - 4.5), (c[0] + 4.5, c[1] + 4.5), (c[0] - 4.5, c[1] + 4.5)], INK, 0.9, fill='#ffffff')
    at = sorted({round(s, 3) for pl in lines if pl['direction'] == 'X' for s in pl['stations']})
    for a, b in zip(at, at[1:]):
        sh.dim(tr(a, by[0]), tr(b, by[0]), b - a, offset=(0, -60), kind='post_spacing')
    text = 'Posts: %d on %d post line(s) (%s). Beams: %d (%s).' % (count('posts'), len(lines), sections('posts'), count('beams'), sections('beams'))
    sh.cells.append(dict(sheet=number, schedule='post_counts', record=None, text=text, cells=[str(count('posts')), str(count('beams')), str(len(lines))]))
    return text


def bubble_places(places, at):
    """[(point on paper, name)] and the number of rows for the bubbles of the wall lines of one direction, (position, name) each.
    ``at(position, distance)`` is a point on paper.  Two bubbles that would touch stand one behind the other."""
    rows, out = [], []
    for pos, name in sorted(set(places)):
        c = at(pos, 0); i = next((i for i, last in enumerate(rows) if math.dist(c, last) >= 33), len(rows)); rows[i:i + 1] = [c]
        out.append((at(pos, 70 + 33 * i), name))
    return out, max(1, len(rows))


def _plan_dimensions(sh, model, tr, bx, by):
    """Wall-line spacings outside the plan, and the bubbles that name the lines."""
    left = lambda pos, d: (tr(bx[0], pos)[0] - d, tr(bx[0], pos)[1]); above = lambda pos, d: (tr(pos, by[1])[0], tr(pos, by[1])[1] + d)
    for direction, at, out in (('X', left, lambda d: (-d, 0)), ('Y', above, lambda d: (0, d))):
        places = [(w['pos_in'], w['label'].split('/')[0]) for w in model['wall_lines'].values() if w['grid'] and w['direction'] == direction]
        pos = sorted({p for p, _name in places}); bubbles, rows = bubble_places(places, at); far = 33 * (rows - 1)
        for a, b in zip(pos, pos[1:]):
            sh.dim(at(a, 0), at(b, 0), b - a, offset=out(105 + far), kind='wall_line_spacing')
        if len(pos) > 2:
            sh.dim(at(pos[0], 0), at(pos[-1], 0), pos[-1] - pos[0], offset=out(133 + far), kind='overall')
        for (px, py), name in bubbles:                                             # after the dimensions, whose lines pass behind them
            sh.bubble(px, py, name)


# ---- joist zones and panels ----

def zone_parts(zones):
    """(zone, stretches across its span in ft, True when it lies inside another zone).  A zone inside a larger one takes its stretch out of it, so
    every stretch names the joists that lie there."""
    across = lambda z: ('x_ft', 'y_ft') if z['span'] == 'Y' else ('y_ft', 'x_ft'); size = lambda z: (z['x_ft'][1] - z['x_ft'][0]) * (z['y_ft'][1] - z['y_ft'][0])
    inside = lambda a, b: a is not b and size(a) < size(b) - 1e-6 and all(b[k][0] - 1e-6 <= a[k][0] and a[k][1] <= b[k][1] + 1e-6 for k in ('x_ft', 'y_ft'))
    out = []
    for z in zones:
        p, s = across(z); parts = [tuple(z[p])]
        for q in zones:
            if inside(q, z) and q[s][0] <= z[s][0] + 1e-6 and q[s][1] >= z[s][1] - 1e-6:
                parts = [(a, b) for lo, hi in parts for a, b in ((lo, min(hi, q[p][0])), (max(lo, q[p][1]), hi)) if b - a > 1e-6]
        out.append((z, parts, any(inside(z, q) for q in zones)))
    return out


def draw_zones(sh, tr, floor, register):
    """Every joist zone with its span arrow and the line across the joists it covers.  Gives the labels."""
    said, labels = OrderedDict(), []

    def arrow(a, b, width):
        sh.line(a, b, BLUE, width); sh.segments.append((a, b))
        for end, other in ((a, b), (b, a)):
            g = math.atan2(other[1] - end[1], other[0] - end[0])
            for d in (0.45, -0.45):
                sh.line(end, (end[0] + 9 * math.cos(g + d), end[1] + 9 * math.sin(g + d)), BLUE, width)
    for z, parts, inner in zone_parts(floor['zones']):
        down = z['span'] == 'Y'; lo, hi = z['y_ft' if down else 'x_ft']; at = (lambda p, q: tr(12 * p, 12 * q)) if down else (lambda p, q: tr(12 * q, 12 * p))
        joist = '%s at %s in. o.c.' % (z['joist'].get('section') or z['joist']['designation'], inches(z['joist']['spacing_in'])); said[joist] = True
        for a, b in parts:
            c, q, g = a + (0.5 if inner else 0.38) * (b - a), lo + (0.62 if inner else 0.38) * (hi - lo), 0.15 if b - a > 1 else 0.0
            arrow(at(c, lo + 0.08 * (hi - lo)), at(c, hi - 0.08 * (hi - lo)), 1.0); arrow(at(a + g, q), at(b - g, q), 0.5)
            m = at(c, q); sh.c.setStrokeColor(BLUE); sh.c.setLineWidth(0.8); sh.c.circle(m[0], m[1], 3.2, stroke=1, fill=0)
            text = joist + (', %s = %s to %s' % ('x' if down else 'y', feet(12 * a), feet(12 * b)) if inner else '')
            labels.append((([at(a + f * (b - a), lo + v * (hi - lo)) for v in (0.5, 0.25, 0.75, 0.15, 0.85) for f in (0.5, 0.7, 0.3, 0.62, 0.8, 0.2)], text, 10, BLUE), dict(back=True)))
            register.value(sh.number, text, dict(type='zone', level=floor['level'], zone=z['id'], part=[a, b], inner=inner))
    sh.cells += [dict(sheet=sh.number, schedule='joist_zone', record=None, cells=[t]) for t in said]
    return labels


def draw_panels(sh, tr, panels, level, register):
    """Outlines and marks of the panels outside the wall lines and decks."""
    for mark, p in panels.items():
        ring = [tr(v[0], v[1]) for v in p['vertices']]; x0, x1 = min(q[0] for q in ring), max(q[0] for q in ring); y0, y1 = min(q[1] for q in ring), max(q[1] for q in ring); along = (0.5, 0.3, 0.7, 0.15, 0.85)
        for a, b in zip(ring, ring[1:] + ring[:1]):
            if math.dist(a, b) > 0.5:
                sh.line(a, b, VIOLET, 1.1, [5, 3])
        if x1 - x0 <= 26 < y1 - y0:                                                # a narrow strip up the sheet: the mark beside it
            spots = [(x, y0 + f * (y1 - y0) - 3) for f in along for x in (x0 - 16, x1 + 16)]
        else:
            spots = [(x0 + f * (x1 - x0), y0 + v * (y1 - y0) + d) for d in ((-3,) if y1 - y0 > 14 else (5, -12)) for v in along for f in along]
        sh.label(spots, mark, 8.5, VIOLET, back=True); register.value(sh.number, mark, dict(type='panel', id=p['id'], level=level))


# ---- legend and notes ----

def _plan_legend(sh, package, model, storey, floor, posts):
    """Legend and wall types.  Gives the height at which the notes start."""
    pd = package['design_context']['physical_design']; x = W - MARGIN - 590; y = H - MARGIN - 60; higher = any(w['first'] > storey for w in model['wall_lines'].values())
    both = model['wall_types'] and model['strap_types']; segment = 'Shear-wall segment or strap-braced bay and type' if both else 'Sheathed shear-wall segment and type' if model['wall_types'] else 'Strap-braced bay and type'
    line = lambda *style: (lambda y: sh.line((x, y + 4), (x + 60, y + 4), *style)); entries = [('Stud wall on its wall line (storey %d)' % storey, line(INK, 1.5))]
    if higher:
        entries.append(('Wall line that starts on a higher level', line(GREEN, 1.3, [9, 5])))
    entries += [(segment, lambda y: sh.poly([(x, y), (x + 60, y), (x + 60, y + 8), (x, y + 8)], ACCENT, 0.6, fill=ACCENT)), ('Tie-down rod', lambda y: _rod_mark(sh, (x + 30, y + 4))), ('Wall opening (header over)', line(BLUE, 0.8, [3, 2]))]
    if floor:
        entries += [('Joist (every joist drawn)', line(LIGHT, 0.6)), ('Joist zone: along the span, and across the joists it covers', line(BLUE, 1.0))]
    if posts:
        entries.append(('Post on its base plate', lambda y: sh.poly([(x + 25, y), (x + 34, y), (x + 34, y + 9), (x + 25, y + 9)], INK, 0.9, fill='#ffffff')))
        if floor:
            entries.append(('Beam between post caps', line(BLUE, 2.2)))
    sh.text(x, y, 'LEGEND', 13, font='Helvetica-Bold'); y -= 26
    for t, sample in entries:
        sample(y); sh.text(x + 76, y, t, 11); y -= 22
    if posts:
        y = sh.wrap(x, y - 4, posts, 560, 10.5) - 6
    y -= 14; sh.text(x, y, 'SHEAR WALL AND BRACED BAY TYPES' if both else 'SHEAR WALL TYPES' if model['wall_types'] else 'BRACED BAY TYPES', 13, font='Helvetica-Bold'); y -= 24
    for t in model['strap_types']:
        y = sh.wrap(x, y, '%s: %s strap, %s; %d %s screws each strap end%s' % (t['mark'], strap_text(t), faces_text(t), t['n_strap'], t['screw'], '; track ' + t['track'] if t['track'] else ''), 560, 10.5) - 5
    for t in model['wall_types']:
        sheathing = with_thickness(specification(pd, t['sheathing_material']), t['thickness_in'])
        y = sh.wrap(x, y, '%s: %s, %s; %s at %s in. edges / %s in. field; studs %s%s' % (t['mark'], sheathing, faces_text(t), t['screw'], inches(t['edge_in']), inches(t['field_in']), t['stud'], ', track ' + t['track'] if t['track'] else ''), 560, 10.5) - 5
    return y - 10


def _plan_notes(sh, y, notes):
    x = W - MARGIN - 590; sh.text(x, y, 'NOTES', 13, font='Helvetica-Bold'); y -= 24
    for t in notes:
        y = sh.wrap(x, y, t, 560, 10.5) - 5
    if y < MARGIN + TITLE_H - 4:
        raise DrawingError('Sheet %s has no room for its legend, wall types and notes' % sh.number)


def plan_notes(sh, package, model, storey, floor, foundation, panels, others, register):
    pd = package['design_context']['physical_design']; lv = {l['level']: l for l in model['levels']}; at = lambda k: (lv[k]['name'], feet(lv[k]['elevation_in']))
    stand = 'storey %d walls, standing on %s (elevation %s).' % ((storey,) + at(storey - 1)); higher = any(w['first'] > storey for w in model['wall_lines'].values())
    notes = ['Every wall line is shown with its lowest storey. Full lines: ' + stand if foundation and higher else 'Walls shown are the ' + stand]
    notes += start_notes(sh, model, register, lambda first: first > storey, 'Dashed: wall lines that start on a higher level%s.' % (', with their own braced segments, tie-down rods and openings' if foundation else ' and have no wall on the storey shown'))
    if storey > 1:
        notes += start_notes(sh, model, register, lambda first: first == storey, 'Of the walls shown, these start above the lowest level with no wall below them.')
    if floor:
        deck = floor['sheathing']
        notes.append('%s framing at %s (elevation %s): %s on the joists shown.' % (('Roof' if floor['kind'] == 'roof' else 'Floor',) + at(floor['level']) + (with_thickness(specification(pd, deck['material']), deck['thickness_in']),)))
    notes += slope_notes((floor['joists'] if floor else []) + list(others))
    if panels:
        first, last = list(panels)[0], list(panels)[-1]; sheet = next((n for n, _t, what in register.sheets if what and what[:2] == ('schedule', PANEL_KEY)), None)
        notes.append(('Dashed outline %s: panel' % first if first == last else 'Dashed outlines %s to %s: panels' % (first, last)) + ' outside the wall lines and decks' + (', see sheet %s.' % sheet if sheet else '.'))
    if foundation:
        notes += grid_notes(sh, package, model, register)
    return notes + ['See the wall elevations (S-2xx) for stud, chord and opening set-out, and the schedules (S-3xx) for sections and capacities.']


def start_notes(sh, model, register, use, words):
    """The wall lines that ``use`` selects by their first storey, with the height at which they start."""
    groups = defaultdict(list); rows = []
    for wl in model['wall_lines'].values():
        if use(wl['first']):
            groups[(wl['first'], round(wl['base_in'], 3))].append(wl)
    for (first, z), wls in sorted(groups.items()):
        level = wls[0]['base_level']; rows.append('%s: from storey %d, lowest bottom track at %s%s' % (', '.join(sorted(w['label'] for w in wls)), first, feet(z), ' (%s)' % level if level else ''))
        register.value(sh.number, rows[-1], dict(type='wall_start', lines=sorted(w['key'] for w in wls), storey=first, height_in=z))
    return ['%s %s.' % (words, '; '.join(rows))] if rows else []


def slope_notes(members):
    """The slope of the framing of a level, for every role whose members all have the same one."""
    found = defaultdict(set)
    for m in members:
        a, b = m['axis']; k = 0 if abs(b[0] - a[0]) >= abs(b[1] - a[1]) else 1; run = abs(b[k] - a[k])
        if run > 24 and abs(b[1 - k] - a[1 - k]) < 1:
            low, high = sorted((a, b), key=lambda p: p[2]); s = round(12 * (high[2] - low[2]) / run, 2); found[role(m)].add((s, 'xy'[k], ('larger' if high[k] > low[k] else 'smaller') if s else ''))
    return ['%s: slope %s in 12, rising towards %s %s.' % (r[:1].upper() + r[1:], num(s, 2), up, axis) for r, slopes in sorted(found.items()) if len(slopes) == 1 for s, axis, up in slopes if s]


def grid_notes(sh, package, model, register):
    """The names of the grid axes of the 3D model beside the wall lines at the same place, when any name differs."""
    rows, differ = [], False
    for g in package['reference_system'].get('grids', []):
        a, b = g['points_in'][0], g['points_in'][-1]; d = 'X' if abs(b[0] - a[0]) > abs(b[1] - a[1]) else 'Y'; pos = a[1] if d == 'X' else a[0]
        names = list(OrderedDict.fromkeys(w['label'].split('/')[0] for w in model['wall_lines'].values() if w['direction'] == d and abs(w['pos_in'] - pos) < 0.05)); differ |= names != [g['label']]
        rows.append((d, pos, '%s = %s' % (g['label'], ' and '.join('wall line ' + n for n in names) or 'no wall line, at %s = %s' % ('y' if d == 'X' else 'x', feet(pos)))))
    if not differ:
        return []
    text = 'Grid axes of the 3D model (IFC) and the wall lines on them: ' + '; '.join(t for _d, _p, t in sorted(rows)) + '.'; register.value(sh.number, text, dict(type='grid_names'))
    return [text]


# ------------------------------------------------------------------------------------------
# elevations
# ------------------------------------------------------------------------------------------

def level_room(model):
    """Width of the level names left of a view."""
    return max(text_width('%s  %s' % (l['name'], feet(l['elevation_in'])), 'Helvetica-Bold', 10.5) for l in model['levels']) + 12


def selections_by_storey(sh, wl, register):
    """Track, tie-down rods and chord pack of a wall line: one text when all storeys agree, else one for each group of storeys."""
    words = (('Track', lambda st: (st.get('track') or {}).get('section')), ('Tie-down rods (dashed)', lambda st: '%s in. dia.' % frac_dia(st['rod']['d_in']) if st.get('rod') else None),
             ('Chord pack each segment end', lambda st: '%d x %s' % (st['chord']['n'], st['chord']['section']) if st.get('chord') else None))
    out = []
    for i, (name, text) in enumerate(words):
        groups = OrderedDict()
        for k in sorted(wl['stories']):
            groups.setdefault(text(wl['stories'][k]), []).append(k)
        for what, ks in groups.items():
            if what is not None:
                out.append('%s%s: %s' % (name, '' if len(groups) == 1 else ', storey %d' % ks[0] if len(ks) == 1 else ', storeys ' + ranges(ks), what))
                register.value(sh.number, out[-1], dict(type='by_storey', line=wl['key'], part=i, storeys=ks, all=len(groups) == 1))
    return out


def shared_rows(sh, model, wl, whole, register):
    """Names the members of this elevation that run on along another wall line of the same axis."""
    groups = defaultdict(list); out = []
    for i, others in sorted(wl['shared'].items()):
        groups[tuple(others)].append(i)
    for others, ids in sorted(groups.items()):
        count = Counter(role(whole[i]) for i in ids); sheets = [elevation_number(model, o) for o in others]
        out.append('Run on along line %s (%s), cut here where the lines meet: %s.' % (' and '.join(model['wall_lines'][o]['label'] for o in others), ', '.join(sheets), ', '.join('%d x %s' % (c, r) for r, c in sorted(count.items()))))
        register.value(sh.number, out[-1], dict(type='along', line=wl['key'], others=list(others), ids=ids, sheets=sheets))
    return out


def draw_elevation(sh, package, model, wl, number, register):
    ph = package['physical']; L = wl['length_in']; levels = model['levels']; profiles = {p['id']: p for p in ph['profiles']}; left = level_room(model)
    P0, u, _n, _L = line_frame(package['design_context']['physical_design']['wall_lines'][wl['key']]); proj = lambda c: (station(P0, u, c), c[2])
    # the texts first: they decide how much of the sheet is left for the view
    ids = {m['id'] for m in wl['others']} | set(wl['shared']); whole = {m['id']: m for m in ph['members'] if m['id'] in ids}; list_width = W - 2 * MARGIN - 700
    lists = [('OTHER MEMBERS ON THIS LINE (green)', count_rows(sh, [whole[m['id']] for m in wl['others']], model, wl['key'], register, 'line_members')), ('MEMBERS THAT RUN ON', shared_rows(sh, model, wl, whole, register))]
    heading = ['%s-direction line at %s = %s' % (wl['direction'], 'y' if wl['direction'] == 'X' else 'x', feet(wl['pos_in']))] + selections_by_storey(sh, wl, register)
    counts = Counter((m['storey'], m['role'], m['profile']) for m in wl['members'] if m['kind'] == 'stud')
    head = max(lists_height(sh, lists, list_width, 3) + 24, 60 + 15.2 * sum(len(sh.lines(t, 530, 10.5)) for t in heading)); foot = 17 + 14 * math.ceil(len(counts) / 5.0)
    heights = [l['elevation_in'] for l in levels] + [p[2] for m in wl['others'] for p in m['axis']] + [m[z] for m in wl['members'] for z in ('z0', 'z1') if m['kind'] != 'tie_rod']; top = max(heights)
    y0 = MARGIN + TITLE_H + foot + 118
    tr, den = sh.view((MARGIN + 50 + left, y0, W - 2 * MARGIN - left - 220, H - MARGIN - head - 70 - y0), ((0.0, L), (min(heights), top)))
    sh.rows[-1]['scale'] = '1:%d' % den
    level_lines(sh, tr, model, 0.0, L, left)
    for a, b in zip(levels, levels[1:]):
        sh.dim(tr(L, a['elevation_in']), tr(L, b['elevation_in']), b['elevation_in'] - a['elevation_in'], offset=(70, 0), kind='storey_height')
    labels = _elevation_segments(sh, tr, wl)
    _elevation_lines(sh, tr, wl)
    boxes = draw_others(sh, tr, model, wl['others'], profiles, proj)
    for o in wl['openings']:
        q = [tr(o['s0'], o['z0']), tr(o['s1'], o['z0']), tr(o['s1'], o['z1']), tr(o['s0'], o['z1'])]
        sh.poly(q, BLUE, 0.7); sh.line(q[0], q[2], BLUE, 0.3); sh.line(q[1], q[3], BLUE, 0.3)
    register.show(number, [m['id'] for m in wl['members'] + wl['others']] + [o['id'] for o in wl['openings']])
    _elevation_setout(sh, tr, wl, max(heights[len(levels):] or [top]), heights[:len(levels)], register)
    if wl['first'] > 1:
        t = 'This wall line starts at storey %d: lowest bottom track at %s%s. No wall of this line stands below it.' % (wl['first'], feet(wl['base_in']), ' (%s)' % wl['base_level'] if wl['base_level'] else '')
        c = tr(L / 2, wl['base_in']); sh.text(c[0], c[1] - 100, t, 10.5, GREEN, 'Helvetica-Bold', 'middle'); register.value(number, t, dict(type='wall_start', lines=[wl['key']], storey=wl['first'], height_in=wl['base_in']))
    for spots, t in labels:
        sh.label(spots, t, 11.5, ACCENT, back=True)
    label_others(sh, boxes)
    draw_lists(sh, MARGIN + 40, H - MARGIN - 24, lists, list_width, 3, GREEN)
    x = W - MARGIN - 550; y = H - MARGIN - 40; sh.text(x, y, 'WALL LINE %s' % wl['label'], 15, font='Helvetica-Bold'); y -= 20
    for t in heading:
        y = sh.wrap(x, y, t, 530, 10.5) - 1
    x = MARGIN + 60; y = MARGIN + TITLE_H + foot; sh.text(x, y, 'FRAMING ON THIS LINE (count by storey)', 11.5, font='Helvetica-Bold')
    for i, ((k, name, profile), n) in enumerate(sorted(counts.items())):
        t = 'Storey %d: %d x %s (%s)' % (k, n, profile, name); sh.text(x + i % 5 * 430, y - 17 - 14 * (i // 5), t, 10)
        sh.cells.append(dict(sheet=number, schedule='elevation_counts', record=None, text=t, cells=[wl['key'], str(k), name, profile, str(n)]))


def _elevation_segments(sh, tr, wl):
    """Sheathed segments and strap-braced bays.  Gives their type marks."""
    labels = []
    for pn in wl['panels']:
        if pn.get('face') != '+':
            continue
        if pn.get('strap'):
            for x0, z0, x1, z1 in pn['diagonals']:
                sh.line(tr(x0, z0), tr(x1, z1), ACCENT, 1.6)
        else:
            sh.poly([tr(pn['s0'], pn['z0']), tr(pn['s1'], pn['z0']), tr(pn['s1'], pn['z1']), tr(pn['s0'], pn['z1'])], ACCENT, 0.9, fill=FILL)
        c = tr((pn['s0'] + pn['s1']) / 2.0, (pn['z0'] + pn['z1']) / 2.0)
        labels.append(([(c[0], c[1] + d) for d in ((14, -24, 30, -40) if pn.get('strap') else (-3, 14, -20, 31))], pn['type']))
    return labels


def _elevation_lines(sh, tr, wl):
    """Studs, tracks, headers and rods on their worklines, which the marks written later avoid."""
    for m in wl['members']:
        a, b = tr(m['s0'], m['z0']), tr(m['s1'], m['z1']); sh.segments.append((a, b))
        if m['kind'] == 'stud':
            sh.line(a, b, INK, 0.9 if m['role'] in ('chord stud', 'jamb stud') else 0.3)
        elif m['kind'] in ('bottom_track', 'top_track'):
            sh.line(a, b, INK, 1.1)
        elif m['kind'] == 'header':
            sh.line(a, b, BLUE, 2.2)
        elif m['kind'] == 'tie_rod':
            sh.line(a, b, ACCENT, 1.1, [5, 3])


def _sheathed(wl, storey, s):
    return any(p['storey'] == storey and not p.get('strap') and p['s0'] < s < p['s1'] for p in wl['panels'])


def _elevation_setout(sh, tr, wl, top, levels, register):
    """Set-out of the braced segments: under the base of this wall line, and at the foot of every further storey where it differs from the storey below."""
    L, base = wl['length_in'], wl['base_in']; cuts = lambda pairs: sorted({0.0, round(L, 4)} | {round(v, 4) for ab in pairs for v in ab}); by = defaultdict(set); below = None

    def row(at, z, offset, kind, size):
        for a, b in zip(at, at[1:]):
            if b - a > 0.5:
                p, q = tr(a, z), tr(b, z); s, beside = size, 0.0; w = text_width(feet(b - a), 'Helvetica', s); short = w > math.dist(p, q) - 6
                if short and kind != 'segment_setout_upper' and (a == at[0] or b == at[-1]):      # a short piece at the end of the row: its text outside
                    beside = (w + math.dist(p, q)) / 2 + 5; beside = -beside if a == at[0] else beside
                elif short:
                    s = 6.0
                if kind == 'segment_setout_upper':                                 # inside the wall: no stud runs through the text
                    w = text_width(feet(b - a), 'Helvetica', s) + 4; sh.c.setFillColor(FILL if _sheathed(wl, k, (a + b) / 2) else '#ffffff')
                    sh.c.rect((p[0] + q[0] - w) / 2, p[1] + offset + 2, w, 0.75 * s + 2, stroke=0, fill=1)
                sh.dim(p, q, b - a, offset=(0, offset), kind=kind, size=s, beside=beside)
    for p in wl['panels']:
        by[p['storey']].add((round(p['s0'], 4), round(p['s1'], 4)))
    for k in sorted(by):
        at = cuts(by[k])
        if at != below and len(at) > 2:                                            # one segment over the whole length: the wall length says it
            if below is None:
                row(at, base, -42, 'segment_setout', 8.5)
            else:
                row(at, min(p['z0'] for p in wl['panels'] if p['storey'] == k), 9, 'segment_setout_upper', 8)
        if at != below:
            for a, b in sorted(by[k]):
                register.value(sh.number, feet(b - a), dict(type='segment', line=wl['key'], storey=k, length_in=b - a))
        below = at
    sh.dim(tr(0, base), tr(L, base), L, offset=(0, -78), kind='wall_length')
    if wl['openings']:
        offset = 36                                                                # clear of a level line above the wall
        while any(-3 < tr(0, z)[1] - tr(0, top)[1] - offset < 13 for z in levels):
            offset += 8
        row(cuts({(o['s0'], o['s1']) for o in wl['openings']}), top, offset, 'opening_setout', 8.5)


def draw_post_line(sh, package, model, pl, number, register):
    """Elevation of an open post line: posts on their base plates, one beam per bay on the post caps."""
    i = 0 if pl['direction'] == 'X' else 1; st = pl['stations']; zs = [l['elevation_in'] for l in model['levels']]; profiles = {p['id']: p for p in package['physical']['profiles']}; left = level_room(model)
    tr, den = sh.view((MARGIN + 50 + left, MARGIN + TITLE_H + 190, W - 2 * MARGIN - left - 220, H - 2 * MARGIN - TITLE_H - 330), ((st[0], st[-1]), (zs[0], zs[-1])))
    sh.rows[-1]['scale'] = '1:%d' % den
    level_lines(sh, tr, model, st[0], st[-1], left)
    for q in pl['posts']:
        w = max(profile_extents(profiles[q['profile']], profiles)) / 2.0; s = q['axis'][0][i]
        sh.poly([tr(s - w, q['axis'][0][2]), tr(s + w, q['axis'][0][2]), tr(s + w, q['axis'][1][2]), tr(s - w, q['axis'][1][2])], INK, 0.9, fill=FILL)
    for q in pl['beams']:
        d = profile_extents(profiles[q['profile']], profiles)[1] / 2.0; a, b = q['axis']
        sh.poly([tr(a[i], a[2] - d), tr(b[i], b[2] - d), tr(b[i], b[2] + d), tr(a[i], a[2] + d)], BLUE, 0.9, fill=FILL)
    register.show(number, [q['id'] for q in pl['posts'] + pl['beams']])
    for a, b in zip(st, st[1:]):
        sh.dim(tr(a, zs[0]), tr(b, zs[0]), b - a, offset=(0, -40), kind='post_spacing')
    if len(st) > 2:
        sh.dim(tr(st[0], zs[0]), tr(st[-1], zs[0]), st[-1] - st[0], offset=(0, -78), kind='overall')
    sh.dim(tr(st[-1], zs[0]), tr(st[-1], pl['post_top_in']), pl['post_top_in'] - zs[0], offset=(105, 0), kind='post_height')
    x = MARGIN + 40; y = MARGIN + TITLE_H + 92; sections = lambda what: ', '.join(sorted({q['profile'] for q in pl[what]}))
    sh.text(x, y, 'POST LINE %s' % pl['label'], 13, font='Helvetica-Bold'); y -= 20
    text = '%d posts %s, top of post at %s; %d beams %s, one per bay between post caps.' % (len(pl['posts']), sections('posts'), feet(pl['post_top_in']), len(pl['beams']), sections('beams'))
    y = sh.wrap(x, y, text, 1100, 10.5) - 4
    sh.cells.append(dict(sheet=number, schedule='post_line', record=None, text=text, cells=[pl['id'], str(len(pl['posts'])), str(len(pl['beams'])), sections('posts'), sections('beams')]))
    sh.wrap(x, y, 'Strap-braced panels standing under the beams are drawn on their own wall elevations. Post bases, post caps and the member schedules are on the detail and schedule sheets.', 1100, 10, color=GREY)


# ------------------------------------------------------------------------------------------
# building sections
# ------------------------------------------------------------------------------------------

def section_cuts(model):
    """Two cuts, each midway between two walls and as near the middle of the building as possible: (name, axis across the cut, position)."""
    bx, by = plan_bounds(model); out = []
    for name, k, (lo, hi), direction in (('A', 1, by, 'X'), ('B', 0, bx, 'Y')):
        at = sorted({w['pos_in'] for w in model['wall_lines'].values() if w['direction'] == direction} | {lo, hi}); gaps = [(a, b) for a, b in zip(at, at[1:]) if b - a > 2 * SECTION_DEPTH + 2]
        if gaps:
            a, b = min(gaps, key=lambda g: abs((g[0] + g[1]) / 2 - (lo + hi) / 2)); out.append((name, k, round((a + b) / 2, 3)))
    return out


def draw_section(sh, package, model, name, k, cut, register):
    """The members between the cut and SECTION_DEPTH behind it, with levels, wall bases and slopes."""
    members = package['physical']['members']; profiles = {p['id']: p for p in package['physical']['profiles']}; h = 1 - k; proj = lambda c: (c[h], c[2]); levels = model['levels']; base = levels[0]['elevation_in']; left = level_room(model)
    view = [(m, q) for m, q in ((m, clip(m, k, cut, cut + SECTION_DEPTH)) for m in members) if q]; pts = [proj(c) for _m, q in view for c in member_corners(q, profiles)]
    walls = sorted([w for w in model['wall_lines'].values() if w['direction'] == 'XY'[k] and w['start_in'] <= cut + SECTION_DEPTH and w['start_in'] + w['length_in'] >= cut], key=lambda w: w['pos_in'])
    across = [p[0] for p in pts] + [w['pos_in'] for w in walls] or list(plan_bounds(model)[h]); lo, hi = min(across), max(across); heights = [p[1] for p in pts] + [base, levels[-1]['elevation_in']]
    said = 'Cut at %s = %s; %d members from the cut to %s behind it are drawn.' % ('xy'[k], feet(cut), len(view), feet(SECTION_DEPTH)); register.value(sh.number, said, dict(type='section', axis=k, cut=cut, depth=SECTION_DEPTH, count=len(view)))
    top = max(c[2] for m in members for c in member_corners(m, profiles)); highest = 'Highest steel in the building: %s.' % feet(top); register.value(sh.number, highest, dict(type='top', value=top)); bases = []
    for w in walls:
        if w['has_track']:
            bases.append('Wall line %s: lowest bottom track at %s.' % (w['label'], feet(w['base_in']))); register.value(sh.number, bases[-1], dict(type='wall_base', line=w['key']))
    lists = [('SECTION %s-%s' % (name, name), [said, highest] + ['%d x %s' % (c, r) for r, c in sorted(Counter(role(m) for m, _q in view).items())]), ('WALL BASES', bases or ['No wall with a bottom track crosses this section.'])]
    width = W - 2 * MARGIN - 80; foot = lists_height(sh, lists, width, 4); y0 = MARGIN + TITLE_H + foot + 130
    tr, den = sh.view((MARGIN + 60 + left, y0, W - 2 * MARGIN - left - 300, H - MARGIN - 60 - y0), ((lo, hi), (min(heights), max(heights)))); sh.rows[-1]['scale'] = '1:%d' % den
    level_lines(sh, tr, model, lo, hi, left, 60)
    mk = marks(model); flat, slopes = OrderedDict(), OrderedDict()
    for m, q in view:
        color = ACCENT if m['kind'] in ('strap', 'tie_rod') else BLUE if m['kind'] == 'joist' else INK; draw_member(sh, tr, q, profiles, proj, color, 0.5)
        a, b = [proj(p) for p in m['axis']]; run, rise = abs(b[0] - a[0]), abs(b[1] - a[1])
        if run > 24 and 0.05 < rise <= run and m['kind'] not in ('strap', 'tie_rod'):
            slopes.setdefault((mark_of(mk, m), round(12 * rise / run, 2)), (m, a, b))
        elif run > 24 and rise <= 0.05:
            flat.setdefault(mark_of(mk, m), (m, a, b, color))

    def beside(m, a, b):
        up = profile_extents(profiles[m['profile_id']], profiles)[1] * 36.0 / den + 5; at = [tr(a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1])) for f in (0.5, 0.4, 0.6, 0.3, 0.7, 0.2, 0.8)]
        inside = [(x, y - 3) for x, y in at] if up > 13 else []                      # a member deep enough on paper carries its mark
        return inside + [(x, y + up) for x, y in at] + [(x, y - up - 7) for x, y in at]
    # the section, not the mark: a schedule may hold a design record with the name of a mark
    for (_mark, s), (m, a, b) in sorted(slopes.items()):
        t = '%s: %s in 12' % (m['profile_id'], num(s, 2)); sh.label(beside(m, a, b), t, 9, BLUE, back=True); register.value(sh.number, t, dict(type='slope', member=m['id'], axis=h))
    for m, a, b, color in flat.values():
        sh.label(beside(m, a, b), m['profile_id'], 8.5, color, back=True)
    for a, b in zip(levels, levels[1:]):
        sh.dim(tr(hi, a['elevation_in']), tr(hi, b['elevation_in']), b['elevation_in'] - a['elevation_in'], offset=(96, 0), kind='level_height')
    chain(sh, tr, lambda s, z: (s, z), [w['pos_in'] for w in walls], base, (0, -52), 'section_walls', register, h)
    for (px, py), mark in bubble_places([(w['pos_in'], w['label'].split('/')[0]) for w in walls], lambda pos, d: (tr(pos, base)[0], tr(pos, base)[1] - d - (14 if d else 0)))[0]:
        sh.bubble(px, py, mark)
    sh.cells.append(dict(sheet=sh.number, schedule='section', record=None, text=said, cells=[name, str(len(view))]))
    draw_lists(sh, MARGIN + 40, MARGIN + TITLE_H + foot, lists, width, 4)
