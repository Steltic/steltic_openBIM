"""Schedules that every building type of the native CFS drawing set has (see ``cfs_native_pdf``), and the columns they share.

A schedule is ``dict(title, headers, widths, rows)``; a row is ``dict(record, cells)`` with the design record it prints.
"""
from collections import OrderedDict, defaultdict
import re

from .cfs_native_sheet import DrawingError, num, readable, role

REPORT_ONLY = {'combos': 'load combinations', 'sample_calcs': 'worked calculations'}          # tables that stand in the design report only
DESCRIPTION = ('section', 'selection', 'components')
# suffix of a record field -> (type, unit)
QUANTITY = (('_kipin', ('moment', 'kip-in.')), ('_kipft', ('moment', 'kip-ft')), ('_plf', ('unit shear', 'lb/ft')), ('_kip', ('force', 'kip')), ('_lb', ('force', 'lb')), ('_psf', ('pressure', 'lb/sq ft')), ('_ksi', ('stress', 'ksi')))
UNIT = (('_kip_ft', 'kip/ft'), ('_kipin', 'kip-in.'), ('_kipft', 'kip-ft'), ('_kip', 'kip'), ('_plf', 'lb/ft'), ('_psf', 'psf'), ('_ksi', 'ksi'), ('_in', 'in.'), ('_ft', 'ft'), ('_lb', 'lb'))
LEADING = ('storey', 'story', 'level', 'item', 'member', 'element', 'check', 'wall', 'part', 'line', 'zone', 'flange', 'load', 'held_by', 'forces')          # first columns of a table without a layout of its own


def records_of(package, *tables):
    return [r for r in package.get('design_records', []) if r['table'] in tables]


# ---- texts ----

def words(v):
    """The words of a text without punctuation, to compare two texts."""
    return re.findall(r'[^\s{}\[\]()\'",;:]+', str(v).replace('_', ' ').lower())


def demand_label(record, reg):
    """'Moment (kip-in.)' for the demand of a record: its own type and unit, else those of the one field of the record that carries the same number with its unit in the name."""
    d = record['data']; v = d.get('demand')
    if v is None:
        return reg.lack('%s: demand' % record['id'])
    if isinstance(v, str):
        return 'stated in the demand' if v else reg.lack('%s: demand' % record['id'])
    if d.get('demand_type') and d.get('demand_unit'):
        t, u = str(d['demand_type']), str(d['demand_unit'])
    else:
        hits = {q for k, w in d.items() if isinstance(w, (int, float)) and not isinstance(w, bool) and k != 'demand' and abs(abs(w) - abs(v)) <= 1e-9 * max(1.0, abs(v)) for q in [next((u for s, u in QUANTITY if k.endswith(s)), None)] if q}
        if len(hits) != 1:
            return reg.lack('%s: demand_type and demand_unit' % record['id'])
        t, u = hits.pop()
    return '%s (%s)' % (t[:1].upper() + t[1:], u)


# ---- columns ----

def add_column(table, i, header, width, text):
    """The table with one more column at place i; wide columns give the room. ``text`` turns a row into its cell."""
    wide = sum(v for v in table['widths'] if v > 400); f = max(0.45, (wide - width) / wide) if wide > 1.2 * width else 1.0; w = [v * f if v > 400 else v for v in table['widths']]
    return dict(table, headers=table['headers'][:i] + [header] + table['headers'][i:], widths=w[:i] + [width] + w[i:], rows=[dict(r, cells=r['cells'][:i] + [text(r)] + r['cells'][i:]) for r in table['rows']])


def with_place(table, package):
    """Adds the place that the records name for their items, behind the item; the table as it is when no record names one or the table prints it already."""
    at = {r['id']: r['data'].get('where') for r in package.get('design_records', []) if isinstance(r['data'].get('where'), str)}
    if all(at.get(r['record']) is None or words(at[r['record']]) in [words(c) for c in r['cells']] for r in table['rows']):
        return table
    return add_column(table, 1, 'Where', 330, lambda r: at.get(r['record']) or '-')


def with_descriptions(table, package):
    """Section, selection and components of a record each in a column: adds those that the table does not print yet."""
    recs = {r['id']: r['data'] for r in package.get('design_records', [])}

    def printed(r, key):
        return words(readable(recs[r['record']][key])) in [words(readable(c)) for c in r['cells']]
    for key in DESCRIPTION:
        lack = {r['record'] for r in table['rows'] if (recs.get(r['record']) or {}).get(key) and not printed(r, key)}
        if lack:
            shown = [k for r in table['rows'] for k, c in enumerate(r['cells']) for q in DESCRIPTION if (recs.get(r['record']) or {}).get(q) and words(readable(c)) == words(readable(recs[r['record']][q]))]
            text = {i: readable(recs[i][key]) for i in lack}
            table = add_column(table, max(shown, default=0) + 1, key.capitalize(), 460 if max(len(str(t)) for t in text.values()) > 45 else 260, lambda r: text.get(r['record'], '-'))
    return table


# ---- tables ----

def connections(package, reg):
    rows = []
    for r in records_of(package, 'connections'):
        d = r['data']; rows.append(dict(record=r['id'], cells=[d.get('id'), d.get('type') or '-', d.get('components') or d.get('selection') or '-', demand_label(r, reg), num(d.get('demand'), 2), num(d.get('capacity'), 2), num(d.get('DC'), 2)]))
    t = dict(title='Connection schedule', headers=['Record', 'Connection', 'Components', 'Type of demand', 'Demand', 'Capacity', 'D/C'], widths=[270, 440, 860, 230, 140, 140, 110], rows=rows)
    return with_descriptions(with_place(t, package), package)


def materials(package, reg):
    """The materials table of the records; without one, the materials that the physical model declares, with the members and parts that use them."""
    rows = [dict(record=r['id'], cells=[r['data'].get(k) or '-' for k in ('item', 'spec', 'strength', 'used')]) for r in records_of(package, 'materials')]
    if not rows:
        ph = package['physical']; use = defaultdict(set)
        for m in ph['members']:
            use[m.get('material_id')].add(role(m))
        for t in ph.get('assemblies', []):
            for p in t['parts']:
                use[p.get('material_id')].add(p['kind'].replace('_', ' '))
        for m in ph.get('materials', []):
            strength = m.get('strength') or ', '.join('%s = %s ksi' % (k[:2], num(m[k], 0)) for k in ('Fy_ksi', 'Fu_ksi') if m.get(k) is not None) or reg.lack('material %s: strength' % m['id'])
            rows.append(dict(record=None, cells=[m['id'], m.get('specification') or reg.lack('material %s: specification' % m['id']), strength, ', '.join(sorted(use[m['id']])) or 'not used by a member or part']))
    return dict(title='Materials', headers=['Item', 'Specification', 'Strength', 'Used for'], widths=[470, 560, 560, 560], rows=rows)


DRIFT = (('direction', 'Direction', None, 120), ('line', 'Wall line', None, 160), ('story', 'Storey', 0, 110), ('drift_amplified', 'Design storey drift ratio', 4, 300), ('limit', 'Allowable drift ratio', 4, 280),
         ('theta', 'Stability coefficient', 3, 280), ('theta_max', 'Largest allowed', 3, 220))


def drift(rows, reg):
    """Storey drift and stability. ``rows`` are the drift records that no other schedule prints: one per wall line and storey, or one per named check."""
    def ok(r):
        return {True: 'yes', False: 'NO'}.get(r['data'].get('ok')) or reg.lack('%s: ok' % r['id'])
    out = []
    if any(r['data'].get('check') for r in rows):
        for r in rows:
            d = r['data']; v = d.get('ratio', d.get('value')); lim = d.get('limit', d.get('limit_in'))
            out.append(dict(record=r['id'], cells=[str(d.get('check') or reg.lack('%s: check' % r['id'])).replace('_', ' '), d.get('criterion') or reg.lack('%s: criterion' % r['id']), num(d.get('value_in'), 3),
                                                   num(v, 4) if v is not None else '-' if d.get('value_in') is not None else reg.lack('%s: value' % r['id']), reg.lack('%s: limit' % r['id']) if lim is None else num(lim, 4), ok(r)]))
        return dict(title='Seismic drift and stability schedule', headers=['Check', 'Criterion', 'Drift (in.)', 'Ratio', 'Limit', 'Within limits'], widths=[320, 1000, 220, 220, 220, 200], rows=out)
    for r in rows:
        cells = []
        for f, _t, nd, _w in DRIFT:
            v = r['data'].get(f); cells.append(reg.lack('%s: %s' % (r['id'], f)) if v is None else str(v) if not nd or isinstance(v, str) else num(v, nd))
        out.append(dict(record=r['id'], cells=cells + [ok(r)]))
    return dict(title='Storey drift schedule', headers=[t for _f, t, _n, _w in DRIFT] + ['Within limits'], widths=[w for _f, _t, _n, w in DRIFT] + [180], rows=out)


def heading(key):
    """'V_max_kip' -> 'V max (kip)'."""
    unit = next(((s, u) for s, u in UNIT if key.endswith(s) and len(key) > len(s)), None); t = (key[:-len(unit[0])] if unit else key).replace('_', ' ')
    return t[:1].upper() + t[1:] + (' (%s)' % unit[1] if unit else '')


def field(v, digits=0):
    """Text of one field; ``digits`` are the decimals that the column needs for its other numbers."""
    if isinstance(v, bool):
        return 'yes' if v else 'NO'
    if not isinstance(v, float):
        return str(v)
    t = ('%.4f' % v).rstrip('0').rstrip('.')
    return t if len(t.partition('.')[2]) >= digits else '%.*f' % (digits, v)


def flat_table(name, rows, reg):
    """Every field of a record table that has no layout of its own. None when a record is empty or not flat, or when there are too many fields for a sheet."""
    if not all(r['data'] and all(v is None or isinstance(v, (str, int, float, bool)) for v in r['data'].values()) for r in rows):
        return None
    keys = list(OrderedDict.fromkeys(k for r in rows for k in r['data'])); text = {k for k in keys if any(isinstance(r['data'].get(k), str) for r in rows)}
    keys.sort(key=lambda k: LEADING.index(k) if k in LEADING else len(LEADING) + (k not in text))
    size = {k: max([len(heading(k))] + [len(str(r['data'].get(k) or '')) for r in rows]) for k in keys}; share = {k: max(12, min(size[k], 260)) ** 0.6 for k in text}; room = 2180 - 230 * (len(keys) - len(text))
    widths = [int(room * share[k] / sum(share.values())) if k in text else 230 for k in keys]
    if min(widths) < 120:
        return None
    unit = next((s for s, _u in UNIT if name.endswith(s) and len(name) > len(s)), ''); head = heading(re.sub(r'[ _]schedule$', '', name[:len(name) - len(unit)]) + unit).partition(' (')
    digits = {k: max([len(field(r['data'][k]).partition('.')[2]) for r in rows if isinstance(r['data'].get(k), float)] + [0]) for k in keys}
    return dict(title='%s schedule%s' % (head[0], head[1] + head[2]), headers=[heading(k) for k in keys], widths=widths,
                rows=[dict(record=r['id'], cells=[reg.lack('%s: %s' % (r['id'], k)) if r['data'].get(k) is None else field(r['data'][k], digits[k]) for k in keys]) for r in rows])


def add_common(package, own, reg):
    """The schedules of a building: ``own`` by the module of its type, then connections and materials, drift, and every record table that has no layout."""
    out = OrderedDict(own)
    for key, make in (('connections', connections), ('materials', materials)):
        if key not in out:
            out[key] = make(package, reg)

    def left():
        printed = {r['record'] for s in out.values() for r in s['rows']}; g = OrderedDict()
        for r in package.get('design_records', []):
            if r['table'] not in REPORT_ONLY and not r.get('waived'):
                g.setdefault(r['table'], []).append((r, r['id'] in printed))
        return g
    rows = [r for r, done in left().get('drift_table', []) if not done]
    if rows:
        out['drift'] = drift(rows, reg)
    for name, rs in left().items():
        t = None if any(done for _r, done in rs) else flat_table(name, [r for r, _d in rs], reg)
        if t:
            out['records_' + name] = t
    return out


def guard_records(package, cells):
    """Stops when a design record is on no sheet."""
    seen = {c['record'] for c in cells if c.get('record')}; lost = defaultdict(list)
    for r in package.get('design_records', []):
        if r['table'] not in REPORT_ONLY and not r.get('waived') and r['id'] not in seen:
            lost[r['table']].append(r['id'])
    if lost:
        raise DrawingError('Design records that no sheet prints: ' + '; '.join('%s (%d): %s' % (t, len(v), ', '.join(v[:12])) for t, v in sorted(lost.items())))
