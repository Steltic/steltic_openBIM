"""Sheets of a portal building in the native CFS drawing set (see ``cfs_native_pdf``): base plan, roof plan, one elevation
for every frame type, column line and framed end wall, and the schedules of its records."""
from collections import Counter, OrderedDict, defaultdict
import json
import math

from . import bim_assemblies
from . import cfs_native_portal_walls as walls
from .cfs_native_designs import family_name
from .cfs_native_details import named, outline_edges, plain_shape
from .cfs_native_schedules import demand_label, records_of, with_descriptions, with_place
from .cfs_native_scope import others_number
from .cfs_native_sheet import (ACCENT, BLUE, FILL, GREY, H, INK, MARGIN, TITLE_H, W, DrawingError, dc_cell, draw_member, feet, level_chain, level_lines, many, num, profile_extents,
                               ranges, role, rows_note)
from .pilots import geometry

FRAME_KINDS = ('column', 'rafter', 'hanger_post', 'knee_brace', 'beam', 'post')      # members drawn on the frame elevation
OWN = ('column', 'rafter', 'hanger_post', 'knee_brace')                              # members of the frame itself; posts and beams of an end wall have their own sheet
USUAL, OTHER = 0.6, 2.0                                                              # line widths of purlins and girts: the usual section, any other


# ------------------------------------------------------------------------------------------
# what the sheets show
# ------------------------------------------------------------------------------------------

def bay_of(m, ys):
    """Number of the bay in which a member has its middle; bay n lies between frames n and n + 1."""
    v = (m['axis'][0][1] + m['axis'][1][1]) / 2.0
    return next((i for i, (a, b) in enumerate(zip(ys, ys[1:]), 1) if a - 1e-6 <= v <= b + 1e-6), 0)


def member_lines(package, ys, nearest):
    """Purlin and girt lines: one entry for each section on each line, with the stretches it covers, its members and its bays."""
    profiles = {p['id']: p for p in package['physical']['profiles']}; groups = OrderedDict(); out = []
    for m in package['physical']['members']:
        if m['kind'] in ('purlin', 'girt'):
            a = m['axis'][0]; groups.setdefault((m['kind'], round(a[0], 3), round(a[2], 3), m['profile_id']), []).append(m)
    for (kind, _x, _z, prof), ms in groups.items():
        runs = []; a = ms[0]['axis'][0]
        for u, v in sorted(sorted(p[1] for p in m['axis']) for m in ms):
            if runs and u <= runs[-1][1] + 1.0:
                runs[-1][1] = max(v, runs[-1][1])
            else:
                runs.append([u, v])
        numbered = ms[0].get('host_line') is not None and ms[0].get('line') is not None
        out.append(dict(kind=kind, x=a[0], z=a[2], profile=prof, members=len(ms), ids=[m['id'] for m in ms], runs=runs, bays=sorted({bay_of(m, ys) for m in ms}), depth=profile_extents(profiles[prof], profiles)[1],
                        column_line=nearest(a[0]) if kind == 'girt' else None, host_line=ms[0].get('host_line'), name='%s.%s' % (ms[0]['host_line'], ms[0]['line']) if numbered else 'at %s, height %s' % (feet(a[0]), feet(a[2]))))
    return out


def frame_joints(package):
    """{frame: [(connection, parts, place, extent)]} of the connections with a member that a frame elevation shows. extent: 'own' joins members of the frame itself,
    'inside' also posts and beams of its end wall, 'other' members beyond the frame as well."""
    ph = package['physical']; M = {m['id']: m for m in ph['members']}; T = bim_assemblies.index(ph); J = {j['id']: j.get('point') for j in ph['joints']}; out = defaultdict(list)
    for c in ph['connections']:
        inst = c.get('assembly_instance'); ids = [v for v in (inst or {}).get('bindings', {}).values() if isinstance(v, str) and v in M] or named(package, dict(c, assembly_instance=inst or {}))[0]
        ms = [M[i] for i in ids]; frames = {int(m['frame']) for m in ms if m.get('frame') is not None and m['kind'] in FRAME_KINDS}; at = inst['origin'] if inst else J.get(c.get('joint_id')); one = len(frames) == 1
        extent = 'own' if one and all(m['kind'] in OWN for m in ms) else 'inside' if one and all(m['kind'] in FRAME_KINDS and m.get('frame') is not None for m in ms) else 'other'
        for n in sorted(frames):
            out[n].append((c, T[inst['template_id']]['parts'] if inst else [], at, extent, any(m['kind'] in OWN and m.get('frame') == n for m in ms)))
    return out


def rounded(v):
    if isinstance(v, (list, tuple)):
        return [rounded(q) for q in v]
    if isinstance(v, dict):
        return {k: rounded(q) for k, q in v.items()}
    return round(v, 3) + 0.0 if isinstance(v, float) else v


def frame_types(rows, joints, materials):
    """Frames are of one type when sections, material and positions of their members agree and also the parts, places and records of their own joints."""
    groups = OrderedDict()
    for r in rows:
        own = []
        for c, parts, at, extent, _held in joints.get(r['frame'], []):
            if extent == 'own':
                f = c.get('assembly_instance') or {}; place = rounded([[at[0], at[2]] if at else None, f.get('x_axis'), f.get('y_axis')])
                own.append(json.dumps([family_name(c), sorted(c.get('design_record_ids') or []), place, sorted(json.dumps([p['kind'], p.get('material_id'), rounded(p['geometry'])], sort_keys=True) for p in parts)], sort_keys=True))
        groups.setdefault((r['signature'], tuple(sorted(str(materials[q['id']]) for q in r['members'])), tuple(sorted(own))), []).append(r)
    return [dict(mark='PF%d' % i, frames=[r['frame'] for r in g], label='%s %s' % ('Frames' if len(g) > 1 else 'Frame', ranges([r['frame'] for r in g])), members=g[0]['members']) for i, g in enumerate(groups.values(), 1)]


def portal_model(package):
    """Frames, column lines, purlin and girt lines, walls and braced bays, read from the located members."""
    ph = package['physical']; profiles = {p['id']: p for p in ph['profiles']}; frames = defaultdict(list); rows = []
    for m in ph['members']:
        if m['kind'] in FRAME_KINDS and m.get('frame') is not None:
            frames[int(m['frame'])].append(m)
    for fi in sorted(frames):
        mem = []
        for m in frames[fi]:
            a, b = sorted(m['axis'], key=lambda p: (p[2], p[0])); w, d = profile_extents(profiles[m['profile_id']], profiles)
            mem.append(dict(id=m['id'], kind=m['kind'], role=role(m), profile=m['profile_id'], a=[a[0], a[2]], b=[b[0], b[2]], depth=d, width=w))
        sig = tuple(sorted((q['kind'], q['profile'], round(q['a'][0], 2), round(q['a'][1], 2), round(q['b'][0], 2), round(q['b'][1], 2)) for q in mem))
        rows.append(dict(frame=fi, y_in=frames[fi][0]['axis'][0][1], members=mem, signature=sig))
    col_x = sorted({round(q['a'][0], 3) for r in rows for q in r['members'] if q['kind'] == 'column'}); ys = [r['y_in'] for r in rows]
    half = max(q['depth'] for r in rows for q in r['members'] if q['kind'] == 'column') / 2.0; ends = [q[k][0] for r in rows for q in r['members'] if q['kind'] == 'rafter' for k in 'ab'] or col_x
    roof_x = (min(ends) if col_x[0] - min(ends) > half + 1.0 else col_x[0], max(ends) if max(ends) - col_x[-1] > half + 1.0 else col_x[-1])      # with an overhang the roof ends outside the columns

    def nearest(x):
        return min(col_x, key=lambda v: abs(v - x))
    straps, struts, bridging = [], [], []
    for m in ph['members']:
        a, b = m['axis']; q = dict(id=m['id'], a=a, b=b, profile=m['profile_id'], column_line=nearest((a[0] + b[0]) / 2.0))
        if walls.is_bracing(m):
            straps.append(dict(q, plane=m['plane'], bay=m.get('bay')))
        elif m['kind'] == 'strut':
            struts.append(dict(q, z=a[2]))
        elif m['kind'] == 'bridging':
            bridging.append(dict(q, plane=m.get('plane'), flange=m.get('flange')))
    joints = frame_joints(package); pm = dict(frames=rows, joints=joints, types=frame_types(rows, joints, {m['id']: m.get('material_id') for m in ph['members']}), column_x=col_x, roof_x=roof_x, exterior_x=list(dict.fromkeys((col_x[0], col_x[-1]))),
                                              lines=member_lines(package, ys, nearest), straps=straps, struts=struts, bridging=bridging, y=ys, top=max(q['b'][1] for r in rows for q in r['members']))
    pm['walls'] = walls.wall_planes(package, pm)
    return pm


# ------------------------------------------------------------------------------------------
# schedules
# ------------------------------------------------------------------------------------------

def schedules(package, model, records, reg):
    out = OrderedDict(); rows = []
    for r in records_of(package, 'members'):
        d = r['data']; rows.append(dict(record=r['id'], cells=[d.get('id'), d.get('section') or '-', d.get('selection') or '-', d.get('bracing_assumption') or '-', d.get('limit_state') or '-', dc_cell(d)]))
    out['frame_members'] = with_descriptions(with_place(dict(title='Portal frame member schedule', headers=['Record', 'Section', 'Make-up', 'Bracing of the flanges', 'Governing limit state', 'D/C'], widths=[170, 250, 760, 600, 480, 100], rows=rows), package), package)
    rows = []
    for r in records_of(package, 'connections'):
        d = r['data']; rows.append(dict(record=r['id'], cells=[d.get('id'), d.get('components') or d.get('selection') or '-', d.get('limit_state') or '-', demand_label(r, reg), num(d.get('demand'), 1), num(d.get('capacity'), 2), dc_cell(d)]))
    out['connections'] = with_descriptions(with_place(dict(title='Frame connection schedule', headers=['Record', 'Components', 'Governing limit state', 'Type of demand', 'Demand', 'Governing capacity', 'D/C'],
                                                           widths=[190, 900, 480, 230, 200, 220, 100], rows=rows), package), package)
    rows = []
    for r in records_of(package, 'anchorage'):
        d = r['data']; rows.append(dict(record=r['id'], cells=[d.get('id'), d.get('selection') or '-', num(d.get('V_design_kip'), 2), num(d.get('T_design_kip'), 2), num(d.get('C_design_kip'), 2), d.get('limit_state') or '-', dc_cell(d)]))
    out['anchorage'] = dict(title='Column base and anchorage schedule (reactions per column base)', headers=['Record', 'Base', 'V (kip)', 'T uplift (kip)', 'C (kip)', 'Governing limit state', 'D/C'], widths=[190, 980, 150, 170, 150, 560, 100], rows=rows)
    rows = []
    for r in records_of(package, 'schedules'):
        for q in r['data'].get('rows') or []:
            rows.append(dict(record=r['id'], cells=[q.get('id'), q.get('member') or '-', q.get('section') or '-', q.get('limit_state') or '-', num(q.get('DC'), 2)]))
        if not r['data'].get('rows'):                    # a schedule with no designed rows (existing work): its scope statement
            rows.append(dict(record=r['id'], cells=[r['data'].get('id'), str(r['data'].get('schedule') or '-'), r['data'].get('selection') or '-', r['data'].get('limit_state') or '-', dc_cell(r['data'])]))
    out['secondary'] = dict(title='Purlin, girt, flange brace and bracing strap schedule', headers=['Row', 'Member', 'Section and connection', 'Governing limit state', 'D/C'], widths=[240, 480, 940, 600, 100], rows=rows)
    rows = [r for r in records_of(package, 'drift_table') if r['data'].get('value_in') is not None and r['data'].get('limit_in') is not None]
    if rows:
        out['serviceability'] = dict(title='Serviceability schedule', headers=['Check', 'Criterion', 'Deflection (in.)', 'Limit (in.)', 'Ratio'], widths=[300, 1300, 220, 220, 120],
                                     rows=[dict(record=r['id'], cells=[str(r['data'].get('check')).replace('_', ' '), r['data'].get('criterion') or '-', num(r['data']['value_in'], 3), num(r['data']['limit_in'], 3), num(r['data'].get('DC'), 2)]) for r in rows])
    return out


# ------------------------------------------------------------------------------------------
# plans
# ------------------------------------------------------------------------------------------

def _count(sh, schedule, cells, text, reg, source):
    """Registers a count row for the certificate and for the read-back; returns its text."""
    sh.cells.append(dict(sheet=sh.number, schedule=schedule, record=None, text=text, cells=cells)); reg.value(sh.number, text, source)
    return text


def _column(pm, x):
    return chr(65 + pm['column_x'].index(x))


def _grid(sh, tr, pm, xlo, xhi):
    """Frame lines (numbered) and column lines (lettered) on a plan whose horizontal axis is the building length."""
    for r in pm['frames']:
        a, b = tr(r['y_in'], xlo), tr(r['y_in'], xhi); sh.line((a[0], a[1] - 30), (b[0], b[1] + 46), GREY, 0.35, [9, 4]); sh.bubble(b[0], b[1] + 62, str(r['frame']), 13)
    for x in pm['column_x']:
        a, b = tr(pm['y'][0], x), tr(pm['y'][-1], x); sh.line((a[0] - 60, a[1]), (b[0] + 30, b[1]), GREY, 0.35, [9, 4]); sh.bubble(a[0] - 76, a[1], _column(pm, x), 13)


def _bays(sh, tr, ys, at, offsets=(-46, -84)):
    """Frame spacings and the building length below a view."""
    for a, b in zip(ys, ys[1:]):
        sh.dim(tr(a, at), tr(b, at), b - a, offset=(0, offsets[0]), kind='frame_spacing', size=8)
    sh.dim(tr(ys[0], at), tr(ys[-1], at), ys[-1] - ys[0], offset=(0, offsets[1]), kind='building_length')


def overhangs(pm):
    """[(from, to)] of the roof outside the exterior column lines."""
    return [(a, b) for a, b in ((pm['roof_x'][0], pm['column_x'][0]), (pm['column_x'][-1], pm['roof_x'][1])) if b > a]


def _plan(sh, pm, across, reg):
    """View, axes and dimensions of a plan that shows the building from ``across[0]`` to ``across[1]``."""
    xlo, xhi = across; ys, cx = pm['y'], pm['column_x']
    tr, den = sh.view((MARGIN + 230, MARGIN + TITLE_H + 330, W - 2 * MARGIN - 470, H - 2 * MARGIN - TITLE_H - 520), ((ys[0], ys[-1]), (xlo, xhi))); sh.rows[-1]['scale'] = '1:%d' % den
    _grid(sh, tr, pm, xlo, xhi); _bays(sh, tr, ys, xlo, (-52, -90))
    for a, b in zip(cx, cx[1:]):
        sh.dim(tr(ys[-1], a), tr(ys[-1], b), b - a, offset=(70, 0), kind='span')
    for a, b in overhangs(pm) if across == pm['roof_x'] else ():
        sh.dim(tr(ys[-1], a), tr(ys[-1], b), b - a, offset=(70, 0), kind='roof_overhang'); reg.value(sh.number, feet(b - a), dict(type='distance', axis=0, a=a, b=b))
    if len(cx) > 2:
        sh.dim(tr(ys[-1], cx[0]), tr(ys[-1], cx[-1]), cx[-1] - cx[0], offset=(112, 0), kind='building_width')
    return tr, den


def draw_base_plan(sh, package, model, number, reg):
    pm = model['portal']; tr, den = _plan(sh, pm, (pm['column_x'][0], pm['column_x'][-1]), reg); xlo, xhi = pm['column_x'][0], pm['column_x'][-1]; k = 72.0 / den; ids = []
    for r in pm['frames']:
        for q in r['members']:
            if q['kind'] == 'column':
                c = tr(r['y_in'], q['a'][0]); w, d = max(5.0, q['width'] * k) / 2, max(5.0, q['depth'] * k) / 2; ids.append(q['id'])
                sh.poly([(c[0] - w, c[1] - d), (c[0] + w, c[1] - d), (c[0] + w, c[1] + d), (c[0] - w, c[1] + d)], INK, 0.9, fill=FILL)
    bays = defaultdict(set); wall = [s for s in pm['straps'] if s['plane'] == 'wall']
    for s in wall:
        bays[(s['column_line'], min(s['a'][1], s['b'][1]), max(s['a'][1], s['b'][1]))].add(s['id'])
    for x, y0, y1 in sorted(bays):
        off = -14 if x <= (xlo + xhi) / 2.0 else 14; a, b = tr(y0, x), tr(y1, x)
        sh.line((a[0], a[1] + off), (b[0], b[1] + off), ACCENT, 2.4); sh.text((a[0] + b[0]) / 2.0, a[1] + off + (-13 if off < 0 else 6), 'XB', 10, ACCENT, 'Helvetica-Bold', 'middle')
    for st in pm['struts']:
        sh.line(tr(st['a'][1], st['a'][0]), tr(st['b'][1], st['b'][0]), BLUE, 1.2)
    rows = [_count(sh, 'plan_counts', ['column bases', str(len(ids)), str(len(pm['frames'])), str(len(pm['column_x']))], '%s on %s and %s.' % (many(len(ids), 'column base'), many(len(pm['frames']), 'frame line'), many(len(pm['column_x']), 'column line')), reg, dict(type='members', ids=ids))]
    for cl, prof in sorted({(s['column_line'], s['profile']) for s in wall}):
        mine = [s for s in wall if (s['column_line'], s['profile']) == (cl, prof)]; nb = len({s['bay'] for s in mine})
        rows.append(_count(sh, 'strap_counts', ['wall', _column(pm, cl), prof, str(nb), str(len(mine))], 'XB on column line %s: %s, %s %s (X pattern, tension only).' % (_column(pm, cl), many(nb, 'braced bay'), many(len(mine), 'strap'), prof), reg, dict(type='members', ids=[s['id'] for s in mine])))
    struts = defaultdict(list)
    for st in pm['struts']:
        struts[(st['column_line'], st['profile'], round(st['z'], 2))].append(st['id'])
    for cl, prof in sorted({k[:2] for k in struts}):                                  # one row, one count for each section on a column line, with its heights
        mine = [i for k, v in struts.items() if k[:2] == (cl, prof) for i in v]; zs = sorted(k[2] for k in struts if k[:2] == (cl, prof))
        rows.append(_count(sh, 'strut_counts', [_column(pm, cl), prof, str(len(mine))], 'Struts (blue) on column line %s at %s above the base: %d x %s.' % (_column(pm, cl), ', '.join(feet(z) for z in zs), len(mine), prof), reg, dict(type='members', ids=mine)))
    reg.show(number, ids + [s['id'] for s in pm['struts']]); y0 = MARGIN + TITLE_H + 170
    rows_note(sh, MARGIN + 60, y0, 'COLUMN BASE AND BRACING PLAN', rows + ['Column bases: see the base detail and the anchorage schedule. Foundations: see general note %d and sheet G-002.' % others_number('portal')], 1000)
    posts = walls.draw_bases(sh, tr, den, package, model, reg)
    if posts:
        rows_note(sh, W / 2 + 60, y0, 'POST AND JAMB BASES (blue squares)', posts, 1000)


def usual_section(lines):
    n = Counter()
    for l in lines:
        n[l['profile']] += l['members']
    return max(sorted(n), key=lambda p: n[p]) if n else None


def draw_lines(sh, tr, lines, across, reg):
    """Purlin or girt lines where the model has members, heavier where the section is not the usual one."""
    usual = usual_section(lines)
    for l in lines:
        for u, v in l['runs']:
            a, b = tr(u, l[across]), tr(v, l[across]); sh.line(a, b, BLUE, USUAL if l['profile'] == usual else OTHER)
            if across == 'z':
                sh.segments.append((a, b))
        reg.show(sh.number, l['ids'])


def line_rows(sh, kind, lines, label, reg, heights=False):
    """Count of the lines and members of every section."""
    out = []
    for prof in sorted({l['profile'] for l in lines}):
        sel = [l for l in lines if l['profile'] == prof]; n = sum(l['members'] for l in sel)
        t = '%ss (blue): %s, %s, %s%s.' % (kind.capitalize(), prof, many(len(sel), 'line'), many(n, 'member'), '; heights above the base %s' % ', '.join(feet(v) for v in sorted({round(l['z'], 2) for l in sel})) if heights else '')
        out.append(_count(sh, 'line_counts', [label, prof, str(len(sel)), str(n)], t, reg, dict(type='members', ids=[i for l in sel for i in l['ids']])))
    return out


def where_rows(sh, lines, kind, reg):
    """Which section is in which bays; nothing when all lines have one section."""
    usual = usual_section(lines); out = []
    for prof in sorted({l['profile'] for l in lines} - {usual}):
        g = defaultdict(list)
        for l in lines:
            if l['profile'] == prof:
                g[tuple(l['bays'])].append(l)
        for bays, q in sorted(g.items()):
            t = '%s (heavy line): %s, %s line%s %s, bay%s %s' % (prof, many(sum(l['members'] for l in q), 'member'), kind, 's' if len(q) > 1 else '', ', '.join(l['name'] for l in q), 's' if len(bays) > 1 else '', ranges(bays)); out.append(t)
            reg.value(sh.number, t, dict(type='where', kind=kind, section=prof, ids=sorted(i for l in q for i in l['ids']), bays=list(bays)))
    if out:
        ids = sorted(i for l in lines if l['profile'] == usual for i in l['ids']); out.append('All other %ss on this sheet: %s, %s.' % (kind, usual, many(len(ids), 'member')))
        reg.value(sh.number, out[-1], dict(type='where', kind=kind, section=usual, ids=ids, bays=None))
    return out


def lap_text(sh, package, model, kind, reg, side=None):
    """How the members of a line meet over the frames, measured on the member axes and compared with the lap that the package states."""
    pm = model['portal']; lap, end = Counter(), Counter(); g = defaultdict(list); stated = package['design_context']['physical_design'].get(kind + 's') or {}; name = kind.capitalize() + 's'
    for m in package['physical']['members']:
        if m['kind'] == kind and (side is None or min(pm['column_x'], key=lambda x: abs(x - m['axis'][0][0])) == side):
            g[(round(m['axis'][0][0], 2), round(m['axis'][0][2], 2))].append(sorted(e[1] for e in m['axis']))
    for q in g.values():
        q.sort()
        for (_a, b), (c, _d) in zip(q, q[1:]):
            if min(abs(v - (b + c) / 2) for v in pm['y']) <= 12.0:              # a gap inside a bay is an opening, not a support
                (lap if b - c > 0.5 else end)[round((b - c) / 2, 2)] += 1
    want = stated['lap_in'] if stated.get('lap_in') is not None else 12.0 * float(stated['lap_ft']) if stated.get('lap_ft') is not None else None
    if want and (set(lap) != {round(float(want), 2)} or end) and (lap or end):
        raise DrawingError('The package states a lap of %s for the %ss; the member axes give %s and %d supports without a lap' % (feet(want), kind, ', '.join('%d x %s' % (n, feet(v)) for v, n in sorted(lap.items())) or 'no lap', sum(end.values())))
    if lap and not end and len(lap) == 1:
        v, n = next(iter(lap.items())); t = '%s are lapped over every interior frame and run %s past it on each side (%d laps on this sheet).' % (name, feet(v), n)
    elif end and not lap:
        t = '%s end at the frames and are not lapped (%d supports between two members).' % (name, sum(end.values()))
    elif not lap and not end:
        t = '%s are single members without a joint over a frame.' % name
    else:
        t = '%s are lapped at %d supports (%s past the frame) and end without a lap at %d.' % (name, sum(lap.values()), ' or '.join(feet(v) for v in sorted(lap)), sum(end.values()))
    reg.value(sh.number, t, dict(type='laps', kind=kind, side=side))
    return t


def bridging_rows(sh, tr, bridging, plane, label, axis, title, reg):
    """Lines of the brace straps on the outer flange, and the count of all; the strap on the inner flange lies behind it."""
    out = []
    for b in bridging:
        if b['flange'] == 'outer':
            sh.line(tr(b['a'][1], b['a'][axis]), tr(b['b'][1], b['b'][axis]), GREY, 0.5, [4, 3])
    for prof, cnt in sorted(Counter(b['profile'] for b in bridging).items()):
        out.append(_count(sh, 'bridging_counts', [plane, label, prof, str(cnt)], '%s (grey dashed, one strap on each flange): %d straps %s.' % (title, cnt, prof), reg, dict(type='members', ids=[b['id'] for b in bridging if b['profile'] == prof])))
    reg.show(sh.number, [b['id'] for b in bridging])
    return out


def draw_roof_plan(sh, package, model, number, reg):
    pm = model['portal']; tr, _den = _plan(sh, pm, pm['roof_x'], reg); lines = [l for l in pm['lines'] if l['kind'] == 'purlin']; draw_lines(sh, tr, lines, 'x', reg); rafters = []
    for r in pm['frames']:
        for q in r['members']:
            if q['kind'] == 'rafter':
                sh.line(tr(r['y_in'], q['a'][0]), tr(r['y_in'], q['b'][0]), INK, 1.5); rafters.append(q['id'])
    roof = [s for s in pm['straps'] if s['plane'] == 'roof']; reg.show(number, rafters + [s['id'] for s in roof])
    for s in roof:
        sh.line(tr(s['a'][1], s['a'][0]), tr(s['b'][1], s['b'][0]), ACCENT, 1.1)
    rows = [_count(sh, 'plan_counts', ['rafters', str(len(rafters)), str(len(pm['frames']))], '%s on %s.' % (many(len(rafters), 'rafter'), many(len(pm['frames']), 'frame line')), reg, dict(type='members', ids=rafters))] + line_rows(sh, 'purlin', lines, 'purlin', reg)
    for prof in sorted({s['profile'] for s in roof}):
        mine = [s for s in roof if s['profile'] == prof]; nb = len({s['bay'] for s in mine})
        rows.append(_count(sh, 'strap_counts', ['roof', '-', prof, str(nb), str(len(mine))], 'Roof-plane bracing (accent): %s, %s %s (X pattern, tension only).' % (many(nb, 'braced bay'), many(len(mine), 'strap'), prof), reg, dict(type='members', ids=[s['id'] for s in mine])))
    rows += bridging_rows(sh, tr, [b for b in pm['bridging'] if b['plane'] == 'roof'], 'roof', '-', 0, 'Purlin brace lines', reg)
    if lines:
        rows.append('Purlin set-out along the slope is on the frame elevation. ' + lap_text(sh, package, model, 'purlin', reg))
    y0 = MARGIN + TITLE_H + 170; rows_note(sh, MARGIN + 60, y0, 'ROOF FRAMING PLAN', rows, 1000); rows = where_rows(sh, lines, 'purlin', reg)
    if rows:
        end = pm['y'][-1]; sh.segments += [(tr(end, x), (tr(end, x)[0] + 70, tr(end, x)[1])) for x in pm['column_x']]
        for l in {l['name']: l for l in lines}.values():
            c = tr(end, l['x']); sh.label([(c[0] + 28, c[1] + d) for d in (-3, 2, -8, 5, -11)], l['name'], 7.5, BLUE)
        rows_note(sh, W / 2 + 60, y0, 'WHERE EACH PURLIN SECTION IS', rows + ['Line numbers (blue, at the right end) are slope and line as in the design package. Bay n lies between frames n and n + 1.'], 1000)


# ------------------------------------------------------------------------------------------
# frame elevations
# ------------------------------------------------------------------------------------------

def plate_edges(connection, parts, profiles):
    """Outline edges of the plates of one connection, projected on the frame plane."""
    f = connection.get('assembly_instance')
    if not f:
        return []
    x, y = f['x_axis'], f['y_axis']; z = bim_assemblies.cross(x, y); out = []
    for p in parts:
        if p['geometry']['type'] in ('box', 'mesh'):
            edges = outline_edges([[list(q) for q in g] for g in geometry.part_faces(p, profiles)])
            out.append([[tuple(f['origin'][k] + q[0] * x[k] + q[1] * y[k] + q[2] * z[k] for k in (0, 2)) for q in e] for e in edges])
    return out


def part_measure(p):
    """Size of a part without its position; left and right hand count as the same."""
    g = p['geometry']
    if plain_shape(g) or g['type'] == 'box':
        return sorted(round(v, 2) for v in g['size']) if g['type'] == 'box' else [round(g['radius'], 3), round(g['length'], 2)]
    pts = [q for f in g.get('faces') or g.get('lines') or [] for q in f]
    return sorted(round(max(q[k] for q in pts) - min(q[k] for q in pts), 2) for k in range(3)) if pts else [g['type']]


def other_connections(joints, frames):
    """[(family, text, ids)]: how many connections of columns and rafters to other members each of these frames has, and where their parts differ."""
    seen = defaultdict(lambda: defaultdict(list)); ids = defaultdict(list); out = []
    for n in frames:
        for c, parts, _at, extent, held in joints.get(n, []):
            if extent != 'own' and held:
                f = family_name(c); ids[f].append(c['id']); seen[f][n].append(json.dumps(sorted([p['kind'], str(p.get('material_id')), part_measure(p)] for p in parts)))
    for fam, by in sorted(seen.items()):
        groups = OrderedDict(); first = set(); text = []
        for n in frames:
            groups.setdefault((len(by[n]) if n in by else 0, tuple(sorted(by.get(n, [])))), []).append(n)
        for (k, _parts), ns in groups.items():
            text.append('%s%s at frame%s %s' % (k or 'none', ' with other parts' if k and k in first else '', 's' if len(ns) > 1 else '', ranges(ns))); first.add(k)
        out.append((fam, '%s: %s' % (fam, '; '.join(text)), ids[fam]))
    return out


def on_sheets(reg, number, fam, ids, frames, every=False):
    """' (sheet S-403b)': where the designs of these connections are drawn."""
    s = sorted({q['sheet'] for q in reg.designs if set(ids) & set(q['ids'])}, key=lambda v: (len(v), v))
    if not s:
        return ''
    t = '(sheet%s %s)' % ('s' if len(s) > 1 else '', ', '.join(s)); reg.value(number, t, dict(type='design_sheets', family=fam, frames=list(frames), ids=sorted(set(ids)), all=every))
    return ' ' + t


def frame_records(package, ftype):
    """The member records that the members of a frame name; every member record when they name none."""
    M = {m['id']: m for m in package['physical']['members']}; ids = {i for q in ftype['members'] for i in M[q['id']].get('design_record_ids') or []}; every = records_of(package, 'members')
    return [r for r in every if r['id'] in ids] or every


def line_text(kind, lines):
    """'Purlins (blue squares): 20 lines, two sections; spacing along the slope 4'-11" / 5'-0"'."""
    at = sorted({(l['x'], l['z'], str(l['host_line'])) for l in lines}); t = '%ss (blue squares): %s, %s' % (kind.capitalize(), many(len({p[:2] for p in at}), 'line'), ' and '.join(sorted({l['profile'] for l in lines})))
    if kind == 'girt':
        return t + '; heights above the base %s.' % ', '.join(feet(v) for v in sorted({round(l['z'], 2) for l in lines}))
    steps = sorted({round(math.dist(a[:2], b[:2]), 2) for a, b in zip(at, at[1:]) if a[2] == b[2]} - {0.0})
    return t + ('; spacing along the slope %s.' % ' / '.join(dict.fromkeys(feet(v) for v in steps)) if steps else '.')


def draw_frame(sh, package, model, number, ftype, reg):
    pm = model['portal']; cx, top, levels = pm['column_x'], pm['top'], model['levels']; xlo, xhi = pm['roof_x']; n0 = ftype['frames'][0]; profiles = {p['id']: p for p in package['physical']['profiles']}; M = {m['id']: m for m in package['physical']['members']}
    box, column = (MARGIN + 330, MARGIN + TITLE_H + 250, W - 2 * MARGIN - 1100, H - 2 * MARGIN - TITLE_H - 400), W - MARGIN - 700; tr, den = sh.view(box, ((xlo, xhi), (0.0, top)))
    if overhangs(pm) and tr(xhi, 0.0)[0] + 170 > column:            # the dimensions right of the roof edge would run into the text
        sh.views.pop(); tr, den = sh.view((box[0], box[1], box[2] - 100, box[3]), ((xlo, xhi), (0.0, top)))
    sh.rows[-1]['scale'] = '1:%d' % den; level_lines(sh, tr, model, xlo, xhi, 250, 60)

    def proj(c):
        return c[0], c[2]
    for q in ftype['members']:
        out = [tr(*p) for p in draw_member(sh, tr, M[q['id']], profiles, proj, INK, 1.0, FILL)]; sh.segments += list(zip(out, out[1:] + out[:1]))
        sh.line(tr(*q['a']), tr(*q['b']), GREY, 0.3, [12, 3, 2, 3]); sh.segments.append((tr(*q['a']), tr(*q['b'])))
    reg.show(number, [q['id'] for r in pm['frames'] if r['frame'] in ftype['frames'] for q in r['members']])
    for l in pm['lines']:
        c = tr(l['x'], l['z']); h = max(3.0, l['depth'] * 36.0 / den); sh.poly([(c[0] - h, c[1] - h), (c[0] + h, c[1] - h), (c[0] + h, c[1] + h), (c[0] - h, c[1] + h)], BLUE, 0.7); sh.boxes.append((c[0] - h, c[1] - h, c[0] + h, c[1] + h))
    for a, b in zip(cx, cx[1:]):
        sh.dim(tr(a, 0.0), tr(b, 0.0), b - a, offset=(0, -46), kind='span')
    for a, b in overhangs(pm):
        sh.dim(tr(a, 0.0), tr(b, 0.0), b - a, offset=(0, -46), kind='roof_overhang'); reg.value(number, feet(b - a), dict(type='distance', axis=0, a=a, b=b))
    if len(cx) > 2:
        sh.dim(tr(cx[0], 0.0), tr(cx[-1], 0.0), cx[-1] - cx[0], offset=(0, -84), kind='building_width')
    level_chain(sh, tr, xhi, levels)
    sh.dim(tr(xhi, 0.0), tr(xhi, top), top, offset=(150, 0), kind='overall_height')
    ref = {d['family']: d['reference'] for d in model['details']}; places = defaultdict(list); own = defaultdict(list)
    for c, parts, at, extent, _held in pm['joints'].get(n0, []):
        if extent != 'other':
            fam = family_name(c); own[fam].append(c['id']); edges = plate_edges(c, parts, profiles); mid = [tuple(sum(v) / len(v) for v in zip(*[q for ab in e for q in ab])) for e in edges]
            at = mid[len(mid) // 2] if mid and max(math.dist(p, q) for p in mid for q in mid) > 60.0 else (at[0], at[2]) if at else None          # parts spread along a member: the reference goes to the middle one
            for a, b in (e for es in edges for e in es):
                if math.dist(a, b) > 0.05:
                    sh.line(tr(*a), tr(*b), INK, 0.8)
            if at:
                places[fam].append(tr(*at))
    for fam, pts in sorted(places.items()):
        for c in pts if len(pts) <= 6 else pts[:1]:
            sh.label([(c[0] + u, c[1] + v) for u, v in ((34, 16), (-34, 16), (34, -26), (-34, -26), (30, -3), (-30, -3), (0, 26), (0, -34), (58, -3), (-58, -3))], ref[fam], 11, ACCENT)
    x = column; y = H - MARGIN - 60; sh.text(x, y, '%s  -  %s' % (ftype['mark'], ftype['label'].upper()), 15, font='Helvetica-Bold'); y -= 26
    for (r, prof), cnt in sorted(Counter((q['role'], q['profile']) for q in ftype['members']).items()):
        k = len(ftype['frames']); t = '%d x %s per frame: %s (%d in the %s)' % (cnt, r, prof, cnt * k, many(k, 'frame'))
        y = sh.wrap(x, y, _count(sh, 'frame_counts', [ftype['mark'], r, prof, str(cnt), str(k), str(cnt * k)], t, reg, dict(type='frame_count', role=r, section=prof, frames=ftype['frames'])), 660, 11) - 3
    y -= 8
    for r in frame_records(package, ftype):
        d = r['data']; sh.text(x, y, r['id'], 11, BLUE, 'Helvetica-Bold'); y -= 16
        y = sh.wrap(x, y, d.get('selection') or d.get('section') or '-', 660, 10.5) - 3; y = sh.wrap(x, y, 'Bracing: %s' % (d.get('bracing_assumption') or '-'), 660, 10.5) - 8
    for kind in ('purlin', 'girt'):
        sel = [l for l in pm['lines'] if l['kind'] == kind]
        if sel:
            t = line_text(kind, sel); y = sh.wrap(x, y, t, 660, 10.5) - 3; reg.value(number, t, dict(type='lines', kind=kind))
    y = sh.wrap(x, y - 8, 'Detail references (accent) are those of the typical details. Chain lines are the analysed member worklines.', 660, 10, color=GREY) - 26; rows = []
    for fam, ids in sorted(own.items()):
        t = '%s: %d x %s' % (ref[fam], len(ids), fam); reg.value(number, t, dict(type='frame_connections', frame=n0, family=fam)); rows.append(t + on_sheets(reg, number, fam, ids, [n0]))
    if rows:
        y = rows_note(sh, x, y, 'CONNECTIONS IN ONE FRAME (plates in heavy outline)', rows, 660, 10.5, 14) - 26
    rows = []
    for fam, text, ids in other_connections(pm['joints'], ftype['frames']):
        t = '%s: %s' % (ref[fam], text); reg.value(number, t, dict(type='frame_others', family=fam, frames=ftype['frames'])); rows.append(t + on_sheets(reg, number, fam, ids, ftype['frames'], True))
    if rows:
        y = rows_note(sh, x, y, 'CONNECTIONS TO OTHER MEMBERS, FOR EACH FRAME', rows, 660, 10.5, 14) - 26
    high = max(l['elevation_in'] for l in levels)
    if feet(top) != feet(high) and abs(top - high) < 12.0:                              # two heights that seem to contradict each other
        t = 'The outer height %s goes to the upper end of the member axes at their cut ends. The level at %s is that of the work points.' % (feet(top), feet(high)); sh.wrap(x, y, t, 660, 10.5); reg.value(number, t, dict(type='outer_height'))


# ------------------------------------------------------------------------------------------
# column lines
# ------------------------------------------------------------------------------------------

def draw_side(sh, package, model, number, cl, reg):
    """Elevation on a column line: columns, girts, wall bracing, door framing and openings."""
    pm = model['portal']; ys = pm['y']; label = _column(pm, cl); columns = [(r, q) for r in pm['frames'] for q in r['members'] if q['kind'] == 'column' and abs(q['a'][0] - cl) < 0.01]; eave = max(q['b'][1] for _r, q in columns)
    above = [] if any(abs(l['elevation_in'] - eave) < 0.01 for l in model['levels']) else [l for l in model['levels'] if eave < l['elevation_in'] <= eave + walls.NEAR_WALL][:1]; levels = [l for l in model['levels'] if l['elevation_in'] <= eave + 0.01] + above          # columns end at their cut length, a little below the eave
    tr, den = sh.view((MARGIN + 230, MARGIN + TITLE_H + 330, W - 2 * MARGIN - 470, H - 2 * MARGIN - TITLE_H - 620), ((ys[0], ys[-1]), (0.0, eave))); sh.rows[-1]['scale'] = '1:%d' % den; level_lines(sh, tr, dict(levels=levels), ys[0], ys[-1], 150, 120 if above else 40)
    girts = [l for l in pm['lines'] if l['kind'] == 'girt' and abs(l['column_line'] - cl) < 0.01]; straps = [s for s in pm['straps'] if s['plane'] == 'wall' and abs(s['column_line'] - cl) < 0.01]; draw_lines(sh, tr, girts, 'z', reg)
    for r, q in columns:
        a, b = tr(r['y_in'], q['a'][1]), tr(r['y_in'], q['b'][1]); sh.line(a, b, INK, 1.8); sh.segments.append((a, b)); c = tr(r['y_in'], eave); sh.bubble(c[0], c[1] + 40, str(r['frame']), 13)
    for s in straps:
        sh.line(tr(s['a'][1], s['a'][2]), tr(s['b'][1], s['b'][2]), ACCENT, 1.3)
    reg.show(number, [q['id'] for _r, q in columns] + [s['id'] for s in straps]); _bays(sh, tr, ys, 0.0); sh.dim(tr(ys[-1], 0.0), tr(ys[-1], eave), eave, offset=(70, 0), kind='eave_height')
    for l in above:
        sh.dim(tr(ys[-1], 0.0), tr(ys[-1], l['elevation_in']), l['elevation_in'], offset=(112, 0), kind='level_height')
    rows = [_count(sh, 'side_counts', [label, 'columns', '-', str(len(columns))], '%s.' % many(len(columns), 'column'), reg, dict(type='members', ids=[q['id'] for _r, q in columns]))] + line_rows(sh, 'girt', girts, 'girt:' + label, reg, heights=True)
    for prof in sorted({s['profile'] for s in straps}):
        mine = [s for s in straps if s['profile'] == prof]
        rows.append(_count(sh, 'side_counts', [label, 'straps', prof, str(len(mine))], 'Wall bracing (accent): %s %s in %s.' % (many(len(mine), 'strap'), prof, many(len({s['bay'] for s in mine}), 'braced bay')), reg, dict(type='members', ids=[s['id'] for s in mine])))
    rows += bridging_rows(sh, tr, [b for b in pm['bridging'] if b['plane'] == 'wall' and abs(b['column_line'] - cl) < 0.01], 'wall', label, 2, 'Girt brace lines', reg)
    if cl not in pm['exterior_x']:
        rows += [] if straps else ['No wall bracing on this interior column line.']
    elif not girts and not straps:
        rows.append('No girts or wall bracing on this line (open side).')
    head = ('COLUMN LINE %s (INTERIOR)' if cl not in pm['exterior_x'] else 'SIDE WALL ON COLUMN LINE %s' if any(l['kind'] == 'girt' for l in pm['lines']) else 'COLUMN LINE %s') % label; y0 = MARGIN + TITLE_H + 190
    rows_note(sh, MARGIN + 60, y0, head, rows, 1000); more = ([lap_text(sh, package, model, 'girt', reg, cl)] if girts else []) + where_rows(sh, girts, 'girt', reg)
    if above:
        more.append('Columns are drawn to their cut ends, %s above the base.' % feet(eave)); reg.value(number, more[-1], dict(type='column_top', x=cl))
    wall = pm['walls'].get(('side', cl), dict(members=[], openings=[])); profiles = {p['id']: p for p in package['physical']['profiles']}; walls.draw_openings(sh, tr, wall['openings'], 1, reg)
    walls.draw_wall_members(sh, tr, wall['members'], model, profiles, lambda c: (c[1], c[2]), reg); more += walls.count_rows(sh, wall['members'], model, label, reg, 'side_framing')
    doors = [d for d in package['design_context']['physical_design'].get('doors') or [] if pm['column_x'][int(d['line']) - 1] == cl]
    for d in doors:
        a, b = ys[int(d['bay']) - 1], ys[int(d['bay'])]; mid = (a + b) / 2.0; w, h = float(d['width_ft']) * 12.0, float(d['height_ft']) * 12.0
        if not any(a - 1 <= v[1] <= b + 1 for o in wall['openings'] for v in o['vertices']):              # an opening of the model is drawn where it is; a door that is only selected, in the middle of its bay
            sh.poly([tr(mid - w / 2, 0.0), tr(mid + w / 2, 0.0), tr(mid + w / 2, h), tr(mid - w / 2, h)], GREY, 0.8, dash=[6, 3])
        more.append('Door in bay %s: %s x %s (dashed).' % (d['bay'], feet(w), feet(h))); reg.value(number, more[-1], dict(type='door', line=d['line'], bay=d['bay']))
    if doors:
        said = ((package['physical'].get('coverage') or {}).get('openings') or {}).get('basis') or reg.lack('physical.coverage.openings.basis'); more.append('Openings, as recorded in the design package: ' + said)
        sh.cells.append(dict(sheet=number, schedule='door_counts', record=None, text=more[-1], cells=[label, str(len(doors))]))
    more += walls.opening_rows(sh, wall['openings'], reg) + ([walls.connection_text(sh, package, model, wall['members'], reg)] if wall['members'] else [])
    if more:
        rows_note(sh, W / 2 + 60, y0, 'GIRTS, DOOR FRAMING AND OPENINGS' if doors or wall['members'] or wall['openings'] else 'GIRTS AND COLUMNS', more, 1000)


# ------------------------------------------------------------------------------------------
# interface of the drawing set
# ------------------------------------------------------------------------------------------

def building_model(package, model):
    """Fills in what the portal sheets show."""
    model['portal'] = portal_model(package)


def sheet_plan(package, model, reg):
    """[(number, title, what)] of the plans and elevations; the first entry of ``what`` names the kind of sheet."""
    pm = model['portal']; first = 200 if len(pm['types']) < 50 else 600; walled = any(l['kind'] == 'girt' for l in pm['lines'])           # an open canopy has column lines but no side walls
    plan = [('S-100', 'Column base and bracing plan', ('portal_base',)), ('S-101', 'Roof framing plan', ('portal_roof',))]
    plan += [('S-%d' % (first + i), 'Portal frame elevation %s: %s' % (t['mark'], t['label']), ('portal_frame', t)) for i, t in enumerate(pm['types'], 1)]
    plan += [('S-%d' % (250 + i), '%s: column line %s' % ('Side wall elevation' if walled else 'Column line elevation (open, no walls)', _column(pm, x)), ('portal_side', x)) for i, x in enumerate(pm['exterior_x'], 1)]
    return plan + walls.end_wall_sheets(pm) + [('S-%d' % (270 + i), 'Interior column line elevation: column line %s' % _column(pm, x), ('portal_side', x)) for i, x in enumerate([x for x in pm['column_x'] if x not in pm['exterior_x']], 1)]


def draw(sh, package, model, number, title, what, reg):
    """Draws one sheet of ``sheet_plan``; the sheet is already started."""
    if what[0] == 'portal_base':
        draw_base_plan(sh, package, model, number, reg)
    elif what[0] == 'portal_roof':
        draw_roof_plan(sh, package, model, number, reg)
    elif what[0] == 'portal_frame':
        draw_frame(sh, package, model, number, what[1], reg)
    elif what[0] == 'portal_side':
        draw_side(sh, package, model, number, what[1], reg)
    elif what[0] == 'portal_endwall':
        walls.draw_end_wall(sh, package, model, what[1], what[2], reg)
    else:
        raise ValueError('Unknown portal sheet ' + str(what[0]))
