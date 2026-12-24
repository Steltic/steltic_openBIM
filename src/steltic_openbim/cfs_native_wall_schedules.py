"""Schedules of wall-framed buildings in the native CFS drawing set (see ``cfs_native_pdf``).

Every row names its design record and prints the values of that record.  Declared lengths are printed as declared, never
rounded to a whole inch.  A demand / capacity ratio stands beside the check that sets it, because the demand and the
capacity in the other columns need not be those of the governing check.
"""
from collections import Counter, OrderedDict
import re

from .cfs_native_sheet import dc_cell, feet, frac_dia, frac_in, inches, num, ranges, readable, record_data, specification, with_thickness

DESCRIPTIONS = ('section', 'selection', 'components')         # what a record may say about its item; a schedule shows each of them
DECKS = ('floor', 'roof')                                     # panels of these kinds are the deck of a floor or roof entry
PANEL_KEY, PANEL_TITLE = 'panels', 'Schedule of panels outside the wall lines and decks'


# ------------------------------------------------------------------------------------------
# selections in words
# ------------------------------------------------------------------------------------------

def wall_type_key(st):
    """Sheathed segment: ('S', material, thickness, faces, edge, field, screw, stud, track); strap-braced bay:
    ('B', material, width, thickness, faces, strap screws, screw, gusset screws, gusset thickness, track)."""
    sh = st.get('sheathing')
    if sh:
        return ('S', sh['material'], round(float(sh['thickness_in']), 4), int(sh['faces']), float(sh['edge_in']), float(sh['field_in']), sh['screw'],
                st['segment_stud']['section'], st['track']['section'])
    sp = st.get('strap')
    if sp:
        return ('B', sp['material'], float(sp['width_in']), round(float(sp['t_in']), 4), int(sp['faces']), int(sp['n_strap']), sp['screw'], int(sp['n_gusset']),
                round(float(sp['gusset']['t_in']), 4), st['track']['section'])
    return None


def faces_text(t):
    return 'both faces' if t['faces'] == 2 else 'one face'


def strap_text(t):
    return '%s in. x %s in.' % (inches(t['width_in']), num(t['t_in'], 4))


def segment_lengths(segments):
    """[[1, 7], [10.5, 15]] (ft) -> '1 x 6'-0", 1 x 4'-6"': every length, longest first."""
    lengths = sorted(((b - a) * 12.0 for a, b in segments), reverse=True)
    count = Counter(feet(v) for v in lengths)
    return ', '.join('%d x %s' % (count[t], t) for t in OrderedDict.fromkeys(feet(v) for v in lengths)) or '-'


def anchor_text(pd, anchor, register):
    """Bottom-track anchors.  Where the package lists stations, the spacing is only their average, so the rule of the package is printed."""
    size = '%s in. dia. %s' % (frac_dia(anchor['d_in']), specification(pd, anchor['material']))
    if anchor.get('stations') and anchor.get('basis'):
        return '%s: %s' % (size, anchor['basis'])
    if anchor.get('spacing_in') is None:
        return '%s, spacing %s' % (size, register.lack('%s: spacing_in' % anchor.get('record')))
    return '%s at %s in. o.c.' % (size, inches(anchor['spacing_in']))


# ------------------------------------------------------------------------------------------
# cells taken from a record
# ------------------------------------------------------------------------------------------

def amount(v):
    """A demand or capacity with the digits it needs."""
    if isinstance(v, str):
        return v
    return '%.*f' % (0 if abs(v) >= 1000 else 1 if abs(v) >= 100 else 2 if abs(v) >= 1 else 4, v)


def governing_check(rec, register):
    """'limit state: demand of capacity unit' of the check that sets the D/C of a record."""
    d = rec['data']
    checks = [c for c in d.get('checks') or [] if isinstance(c, dict) and isinstance(c.get('DC'), (int, float)) and c.get('limit_state')]
    top = max(checks, key=lambda c: c['DC']) if checks else None
    if top and isinstance(d.get('DC'), (int, float)) and abs(top['DC'] - d['DC']) > 0.0051:
        register.lack('%s: the check that gives its D/C %.3f' % (rec['id'], d['DC'])); top = None
    if top is None:
        return str(d.get('limit_state') or '-')
    if top.get('demand') is None or top.get('capacity') is None:
        return str(top['limit_state'])
    return '%s: %s of %s%s' % (top['limit_state'], amount(top['demand']), amount(top['capacity']), ' ' + str(top['unit']) if top.get('unit') else '')


def place(rec, model, shown=()):
    """Where the item of a record is: its own words, else the name of its level, with the wall line and the storeys when neither the words nor the
    cells already shown give them."""
    d = rec['data']; words = d['where'].strip() if isinstance(d.get('where'), str) else ''; more = []
    words = words or next((str(l['name']) for l in model['levels'] if isinstance(d.get('level'), int) and l['level'] == d['level']), '')
    if isinstance(d.get('line'), str) and d['line'] and d['line'] not in shown and not re.search(r'\bline %s(?![\w/])' % re.escape(d['line']), words):
        more.append('line ' + d['line'])
    storeys = [k for k in (d['stories'] if isinstance(d.get('stories'), list) else [d.get('story')]) if isinstance(k, int)]
    if storeys and not re.search(r'\bstor(e?ys?|ies)\b', words, re.I):
        more.append(('storey ' if len(storeys) == 1 else 'storeys ') + ranges(storeys))
    return '%s (%s)' % (words, ', '.join(more)) if words and more else words or ', '.join(more) or '-'


def described(rec, key):
    return readable(rec['data'][key]) if rec['data'].get(key) else '-'


def table(title, columns, rows):
    """A schedule from columns (heading, width, always shown) and rows (record id, cells).  A column that need not be shown is left out when no row fills it."""
    keep = [i for i, (_h, _w, always) in enumerate(columns) if always or any(cells[i] not in ('-', '', None) for _r, cells in rows)]
    return dict(title=title, headers=[columns[i][0] for i in keep], widths=[columns[i][1] for i in keep], rows=[dict(record=rid, cells=[str(cells[i]) for i in keep]) for rid, cells in rows])


def record_table(package, model, register, tables, title, columns):
    """One row for each record of the given tables.  ``columns`` holds (heading, width, function of the record).  The place, the governing check and the
    D/C are added, and a column for each description of the item that no other cell of the row gives."""
    recs = [r for r in package.get('design_records', []) if r['table'] in tables]
    if not recs:
        return None
    head = [(h, w, True) for h, w, _f in columns]
    first = [[f(r) for _h, _w, f in columns] for r in recs]
    more = [[described(r, k) if described(r, k) not in cells else '-' for k in DESCRIPTIONS] for r, cells in zip(recs, first)]
    head = head[:1] + [('Where', 330, False)] + head[1:] + [(k.capitalize(), 460, False) for k in DESCRIPTIONS] + [('Governing check', 620, False), ('D/C', 120, True)]
    rows = [(r['id'], cells[:1] + [place(r, model, cells)] + cells[1:] + extra + [governing_check(r, register), dc_cell(r['data'])]) for r, cells, extra in zip(recs, first, more)]
    return table(title, head, rows)


# ------------------------------------------------------------------------------------------
# schedules by wall line and storey
# ------------------------------------------------------------------------------------------

def type_schedules(pd, model):
    out = OrderedDict()
    if model['wall_types']:
        out['wall_types'] = table('Shear wall types', [('Type', 110, True), ('Sheathing', 560, True), ('Faces', 170, True), ('Sheathing screws', 620, True), ('Segment studs', 230, True), ('Track', 230, True)],
                                  [(None, [t['mark'], with_thickness(specification(pd, t['sheathing_material']), t['thickness_in']), faces_text(t),
                                           '%s at %s in. o.c. edges, %s in. o.c. field' % (t['screw'], inches(t['edge_in']), inches(t['field_in'])), t['stud'], t['track']]) for t in model['wall_types']])
    if model['strap_types']:
        out['strap_types'] = table('Strap-braced bay types (X-bracing, tension-only)',
                                   [('Type', 110, True), ('Strap (each diagonal)', 640, True), ('Faces', 170, True), ('Strap end connection', 560, True), ('Gusset connection', 520, True), ('Track', 230, True)],
                                   [(None, [t['mark'], '%s flat strap, %s' % (strap_text(t), specification(pd, t['material'])), faces_text(t),
                                            '%d %s screws to a %s in. gusset plate each strap end' % (t['n_strap'], t['screw'], num(t['gusset_t_in'], 4)),
                                            '%d %s screws gusset to chord studs and track' % (t['n_gusset'], t['screw']), t['track']]) for t in model['strap_types']])
    return out


def storeys_of(model):
    """(wall line, label, storey, its selections) of every line and storey, from the bottom up."""
    return [(key, wl['label'], k, wl['stories'][k]) for key, wl in model['wall_lines'].items() for k in sorted(wl['stories'])]


def unplaced(package, name, rows):
    """Records of a table that no wall line names: they are listed at the end, so that none is lost."""
    used = {rid for rid, _cells in rows}
    return [r for r in package.get('design_records', []) if r['table'] == name and r['id'] not in used and not r.get('waived')]


def line_schedule(package, model, records, register):
    mark = {use: t['mark'] for t in model['wall_types'] + model['strap_types'] for use in t['used']}
    numbers = lambda d: [num(d.get('v_design_plf'), 0), num(d.get('vn_plf'), 0), num(d.get('capacity'), 0)]
    rows = []
    for key, label, k, st in storeys_of(model):
        chosen = st.get('sheathing') or st.get('strap')
        if chosen:
            rec = records.get(chosen['record']) or dict(id=chosen['record'], data={})
            rows.append((rec['id'], [label, str(k), mark[(key, k)], segment_lengths(st.get('segments_ft', []))] + numbers(rec['data']) + [governing_check(rec, register), dc_cell(rec['data'])]))
    for r in unplaced(package, 'wall_lines', rows):
        rows.append((r['id'], [str(r['data'].get('line') or r['data'].get('id')), str(r['data'].get('story') or '-'), '-', '-'] + numbers(r['data']) + [governing_check(r, register), dc_cell(r['data'])]))
    return table('Shear wall schedule (by wall line and storey)', [('Wall line', 170, True), ('Storey', 100, True), ('Type', 100, True), ('Segments / braced bays', 340, True), ('v design (lb/ft)', 190, True), ('vn (lb/ft)', 170, True),
                                                                  ('phi vn (lb/ft)', 180, True), ('Governing check', 620, False), ('D/C', 110, True)], rows)


def own_storeys(uses):
    """Record id -> the lowest storey that uses it, for (record id, storey) pairs."""
    out = {}
    for rid, k in uses:
        out[rid] = min(k, out.get(rid, k))
    return out


def tension_storey(d, storeys):
    """The storey whose tension the D/C of a tie-down record belongs to."""
    by = d.get('T_design_by_story_kip')
    hits = [k for k in storeys if isinstance(by, dict) and isinstance(by.get(str(k)), (int, float)) and abs(by[str(k)] - (d.get('T_design_kip') or 0.0)) < 0.051]
    return min(hits or storeys)


def tie_down_schedule(package, model, records, register):
    """One row for each wall line and storey.  A record that serves several storeys gives its ratio once, at the storey it was calculated for."""
    pd = package['design_context']['physical_design']; every = storeys_of(model); used = {}
    for key, _label, k, st in every:
        if st.get('rod'):
            used.setdefault((key, st['rod']['record']), []).append(k)
    chord_at = own_storeys(((key, st['chord']['record']), k) for key, _l, k, st in every if st.get('chord'))
    rows = []
    for key, label, k, st in every:
        rod, chord = st.get('rod'), st.get('chord')
        if not rod:
            continue
        h = record_data(records, rod['record']); own = tension_storey(h, used[(key, rod['record'])]); by = h.get('T_design_by_story_kip')
        for f in ('T_design_kip', 'capacity', 'DC'):
            if h.get(f) is None:
                register.lack('%s: %s' % (rod['record'], f))
        there = 'at storey %d' % own
        if isinstance(by, dict):
            tension = num(by[str(k)], 1) if by.get(str(k)) is not None else register.lack('%s: T_design_by_story_kip of storey %d' % (rod['record'], k))
        else:
            tension = num(h.get('T_design_kip'), 1) if k == own else there
        cells = [label, str(k), '%s in. dia. %s' % (frac_dia(rod['d_in']), specification(pd, rod['material'])), tension] + ([num(h.get('capacity'), 1), dc_cell(h)] if k == own else [there, there])
        if chord:
            c = record_data(records, chord['record']); low = chord_at[(key, chord['record'])]
            cells += ['%d x %s' % (chord['n'], chord['section'])] + ([num(c.get('P_design_kip'), 1), num(c.get('capacity'), 1), dc_cell(c)] if k == low else ['at storey %d' % low] * 3)
        else:
            cells += ['-'] * 4
        rows.append((rod['record'], cells))
    for r in unplaced(package, 'holddowns', rows):
        d = r['data']; rows.append((r['id'], [str(d.get('line') or d.get('id')), '-', '-', num(d.get('T_design_kip'), 1), num(d.get('capacity'), 1), dc_cell(d)] + ['-'] * 4))
    return table('Tie-down rod and chord stud schedule', [('Wall line', 140, True), ('Storey', 100, True), ('Tie-down rod (each end of every segment)', 500, True), ('T design (kip)', 180, True), ('phi Rn (kip)', 170, True), ('D/C', 150, True),
                                                         ('Chord studs', 280, True), ('P design (kip)', 190, True), ('phi Pn (kip)', 170, True), ('D/C', 150, True)], rows)


def anchorage_schedule(package, model, records, register):
    pd = package['design_context']['physical_design']; rows = []
    numbers = lambda d: [num(d.get('v_design_plf'), 0), num(d.get('v_capacity_plf'), 0), num(d.get('T_design_kip'), 1)]
    for _key, label, k, st in storeys_of(model):
        if st.get('anchor'):
            rec = records.get(st['anchor']['record']) or dict(id=st['anchor']['record'], data={})
            for f in ('v_design_plf', 'v_capacity_plf', 'T_design_kip', 'DC'):
                if rec['data'].get(f) is None:
                    register.lack('%s: %s' % (rec['id'], f))
            rows.append((rec['id'], [label, str(k), anchor_text(pd, st['anchor'], register)] + numbers(rec['data']) + [governing_check(rec, register), dc_cell(rec['data'])]))
    for r in unplaced(package, 'anchorage', rows):
        rows.append((r['id'], [str(r['data'].get('line') or r['data'].get('id')), '-', described(r, 'selection')] + numbers(r['data']) + [governing_check(r, register), dc_cell(r['data'])]))
    return table('Base anchorage schedule (by wall line and base storey)', [('Wall line', 140, True), ('Storey', 100, True), ('Bottom-track anchors', 640, True), ('v design (lb/ft)', 190, True), ('phi v (lb/ft)', 170, True), ('Rod T design (kip)', 210, True),
                                                                           ('Governing check', 560, False), ('D/C', 110, True)], rows)


# ------------------------------------------------------------------------------------------
# panels that belong to no wall line and to no deck
# ------------------------------------------------------------------------------------------

def panel_level(package, panel):
    """The level the package gives; without one, the first level at or above the top of the panel."""
    if isinstance(panel.get('level'), int):
        return panel['level']
    top = max(v[2] for v in panel['vertices']); levels = sorted((l['elevation_in'], l['level']) for l in package.get('reference_system', {}).get('levels', []))
    return next((k for z, k in levels if z >= top - 1.0), levels[-1][1] if levels else 0)


def loose_panels(package):
    """OrderedDict mark -> panel.  The deck of a framed level is covered by the sheathing note of its framing plan."""
    decks = {f['level'] for f in package['design_context']['physical_design'].get('floors') or []}
    found = [p for p in package['physical'].get('panels') or [] if not p.get('wall_line') and not (p.get('kind') in DECKS and p.get('level') in decks)]
    corner = lambda p: [min(v[k] for v in p['vertices']) for k in (2, 1, 0)]
    found.sort(key=lambda p: (panel_level(package, p), str(p.get('kind')), corner(p), p['id']))
    return OrderedDict(('PN%d' % i, p) for i, p in enumerate(found, 1))


def extent_text(panel, axis):
    a, b = min(v[axis] for v in panel['vertices']), max(v[axis] for v in panel['vertices'])
    return feet(a) if b - a < 0.005 else '%s to %s' % (feet(a), feet(b))


def panel_schedule(package, model, register):
    spec = {m['id']: m.get('specification') for m in package['physical'].get('materials', [])}; rows = []
    for mark, p in model['loose_panels'].items():
        name = p.get('role') or p.get('kind') or register.lack('physical.panels %s: role' % p['id'])
        if not isinstance(p.get('level'), int):
            register.lack('physical.panels %s: level' % p['id'])
        rows.append((None, [mark, str(name).replace('_', ' ')] + [extent_text(p, k) for k in range(3)] + [frac_in(p['thickness']), spec.get(p.get('material_id')) or register.lack('physical.materials %s: specification' % p.get('material_id')),
                                                                                                        readable(p['fastener_schedule']) if p.get('fastener_schedule') else '-', model['plan_of_level'].get(panel_level(package, p), 'on no plan')]))
    return table(PANEL_TITLE, [('Mark', 80, True), ('Panel', 230, True), ('Along x', 250, True), ('Along y', 250, True), ('Height', 250, True), ('Thickness', 110, True), ('Material', 330, True), ('Fasteners', 420, False), ('Plan', 90, True)], rows)


# ------------------------------------------------------------------------------------------

def schedules(package, model, records, register):
    """OrderedDict key -> dict(title, headers, widths, rows); each row names its design record."""
    pd = package['design_context']['physical_design']
    data = lambda key, nd=None: (lambda r: (readable(r['data'][key]) if nd is None else num(r['data'][key], nd)) if r['data'].get(key) is not None else '-')
    out = type_schedules(pd, model)
    out['wall_lines'] = line_schedule(package, model, records, register)
    out['holddowns'] = tie_down_schedule(package, model, records, register)
    out['anchorage'] = anchorage_schedule(package, model, records, register)
    out['studs'] = record_table(package, model, register, ('studs',), 'Stud and chord schedule', [('Record', 220, data('id')), ('Section and spacing', 560, data('section')), ('Bracing basis', 640, data('bracing_assumption')), ('P design (kip)', 180, data('P_design_kip', 1))])
    out['framing'] = record_table(package, model, register, ('framing', 'gravity_framing'), 'Floor and roof framing schedule', [('Record', 220, data('id')), ('Member', 380, data('member')), ('Section', 560, data('section')), ('Span (ft)', 130, data('span_ft', 1))])
    out['collectors'] = record_table(package, model, register, ('collectors',), 'Collector schedule', [('Wall line', 150, data('line')), ('Collector', 860, data('selection')), ('F design (kip)', 180, data('F_design_kip', 1)), ('Capacity (kip)', 180, data('capacity', 1))])
    out['diaphragms'] = record_table(package, model, register, ('diaphragms',), 'Diaphragm schedule', [('Record', 220, data('id')), ('Sheathing and fastening', 760, data('selection')), ('Fpx (kip)', 150, data('Fpx_kip', 1)), ('v design (lb/ft)', 190, data('v_design_plf', 0)),
                                                                                                    ('phi vn (lb/ft)', 180, data('capacity', 0))])
    if model['loose_panels']:
        out[PANEL_KEY] = panel_schedule(package, model, register)
    return OrderedDict((k, s) for k, s in out.items() if s and s['rows'])
