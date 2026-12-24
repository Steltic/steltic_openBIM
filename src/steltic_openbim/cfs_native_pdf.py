"""Engineering drawing set for a natively declared cold-formed steel (CFS) building.

Used only for CFS packages whose physical model was recorded by the CFS engine's native
builder (``design_context.physical_design``).  Hot-rolled (HR) packages never reach this module.

Every value on a sheet is read from the package: geometry from ``physical`` (located studs,
tracks, joists, rods, panels, assembly templates), schedule values from ``design_records``
(the same calculation records the design report prints).  Nothing is inferred, re-designed or
filled from a recipe; what the package does not give is printed as "not given in the package".
Every member, every opening and every design record is on a sheet, otherwise the run stops with
its name.

``generate`` also writes ``cfs_drawing_model.json`` -- the register of what was drawn (sheets,
schedule cells, dimensions, member counts, members per sheet, printed values with their source,
connection designs) that the delivery verification reads back against the PDF, the IFC and the
report.

The sheets come from ``cfs_native_portal`` and ``cfs_native_wall`` (one interface:
``building_model``, ``sheet_plan``, ``draw``, ``schedules``), ``cfs_native_scope`` (cover, notes,
scope), ``cfs_native_schedules`` and ``cfs_native_designs`` / ``cfs_native_details`` (connections).
"""
from collections import Counter, OrderedDict, defaultdict
import hashlib
import math
from pathlib import Path

from .drawing_workflow import fingerprint, write_json
from . import bim_assemblies
from . import cfs_native_designs as designs
from . import cfs_native_portal as portal
from . import cfs_native_scope as scope
from . import cfs_native_wall as wall
from .cfs_native_details import draw_detail
from .cfs_native_schedules import add_common, guard_records
from .cfs_native_sheet import ACCENT, BLUE, FILL, GREY, H, INK, LIGHT, MARGIN, TITLE_H, W, DrawingError, Register, Sheets, ascii_text, feet, num, record_index, role  # noqa: F401

MARKS = {'stud': 'S', 'bottom_track': 'T', 'top_track': 'T', 'joist': 'J', 'header': 'H', 'tie_rod': 'R', 'strap': 'B', 'column': 'C', 'rafter': 'RF', 'purlin': 'P', 'girt': 'G', 'beam': 'BM', 'post': 'PT'}


def is_native_cfs(package):
    pd = (package.get('design_context') or {}).get('physical_design')
    return (package.get('module') == 'CFS' and isinstance(pd, dict) and pd.get('schema') == 'steltic.cfs_physical_design'
            and bool(package['physical'].get('members')) and all(m.get('status') == 'declared' for m in package['physical']['members']))


NAMES = dict(member_marks='made for the drawings: one mark for one kind, role, section and material of member, explained in the member schedule', design_records='names of the design package, the same in the design report and the calculation; a member mark never equals one of them or the name of a grid line')


def names_in_use(package):
    """Every name that the design records and the grid use, in capitals. A mark of the drawings must not mean a second thing."""
    out = {str(g.get('label')).upper() for g in (package.get('reference_system') or {}).get('grids', [])}; todo = [q for r in package.get('design_records', []) for q in (r['id'].split('/')[-1], r['data'])]
    while todo:
        q = todo.pop()
        if isinstance(q, dict):
            todo += [v for kv in q.items() for v in kv]
        elif isinstance(q, (list, tuple)):
            todo += q
        elif isinstance(q, str):
            out.add(q.strip().upper())
    return out


def member_marks(members, used=()):
    """One mark for every kind, role, section and material. When a mark is one of the names in use, all marks with its prefix get another prefix (J1, J2 become MJ1, MJ2)."""
    groups = defaultdict(list); counters = Counter(); out = []; prefix = {}
    for m in members:
        groups[(m['kind'], role(m), m['profile_id'], m['material_id'])].append(math.dist(*m['axis']))
    for (kind, r, section, material), lengths in sorted(groups.items()):
        pf = MARKS.get(kind, 'M'); counters[pf] += 1; prefix.setdefault(pf, pf)
        out.append(dict(mark='%s%d' % (pf, counters[pf]), kind=kind, role=r, section=section, material=material, count=len(lengths),
                        length_min_in=round(min(lengths), 4), length_max_in=round(max(lengths), 4), total_length_ft=round(sum(lengths) / 12.0, 1)))
    for pf in prefix:
        while any('%s%d' % (prefix[pf], i + 1) in used for i in range(counters[pf])) or prefix[pf] != pf and (prefix[pf] in MARKS.values() or list(prefix.values()).count(prefix[pf]) > 1):
            prefix[pf] = 'M' + prefix[pf]
    for row in out:
        pf = MARKS.get(row['kind'], 'M'); row['mark'] = prefix[pf] + row['mark'][len(pf):]
    return out


def connection_families(physical):
    """One typical detail for every connection family, in the order of the package."""
    templates = bim_assemblies.index(physical); fam = OrderedDict(); out = []
    for c in physical['connections']:
        inst = c.get('assembly_instance'); name = designs.family_name(c)
        f = fam.setdefault(name, dict(connections=0, templates=Counter(), representative=None, records=set(), delegated=0))
        f['connections'] += 1; f['records'].update(c.get('design_record_ids') or []); f['delegated'] += c.get('scope') == 'delegated'
        if inst:
            f['templates'][inst['template_id']] += 1; f['representative'] = f['representative'] or c['id']
    for i, (name, f) in enumerate(fam.items(), 1):
        parts = Counter()
        for tid, n in f['templates'].items():
            for p in templates[tid]['parts']:
                parts[p['kind']] += n
        out.append(dict(reference='D%02d' % i, family=name, occurrences=f['connections'], templates=len(f['templates']), representative=f['representative'], records=sorted(f['records']), part_counts=dict(sorted(parts.items())), delegated=f['delegated']))
    return out


def drawing_model(package, reg=None):
    """Everything the sheets print, with its source, as plain data."""
    reg = reg or Register(); pd = package['design_context']['physical_design']; ph = package['physical']; building = portal if pd['kind'] == 'portal' else wall
    model = dict(building_id=package['building_id'], kind=pd['kind'], levels=sorted(package.get('reference_system', {}).get('levels', []), key=lambda r: r['level']), wall_lines=OrderedDict(), wall_types=[], strap_types=[], floors=[], post_lines=[],
                 marks=member_marks(ph['members'], names_in_use(package)), details=connection_families(ph), templates=bim_assemblies.index(ph), members={m['id']: m for m in ph['members']}, schedules=OrderedDict())
    building.building_model(package, model); designs.sort_designs(package, model)
    model['schedules'] = add_common(package, building.schedules(package, model, record_index(package), reg), reg)
    return model


def member_table(package, model, reg):
    spec = {m['id']: m.get('specification') for m in package['physical'].get('materials', [])}
    rows = [dict(record=None, cells=[m['mark'], m['role'], m['section'], m['material'], str(m['count']), feet(m['length_min_in']), feet(m['length_max_in']), num(m['total_length_ft'], 1), spec.get(m['material']) or reg.lack('physical.materials %s: specification' % m['material'])]) for m in model['marks']]
    return dict(title='Member schedule', headers=['Mark', 'Member', 'Section', 'Material', 'Count', 'Shortest', 'Longest', 'Total length (ft)', 'Specification of the material'], widths=[100, 330, 250, 160, 100, 170, 170, 160, 460], rows=rows)


def sheet_plan(package, model, sh, reg):
    """[(number, title, what)] of the whole set, continuation sheets included."""
    building = portal if model['kind'] == 'portal' else wall; table = designs.schedule(package, model, reg)
    if table['rows']:
        model['schedules'][designs.KEY] = table
    plan = [('G-001', 'General notes, design basis and drawing list', ('cover',)), (scope.SCOPE_SHEET, 'Scope, coverage and work by others', ('scope',))] + building.sheet_plan(package, model, reg)
    plan += [('S-%d' % (300 + i), s['title'], ('schedule', key)) for i, (key, s) in enumerate(model['schedules'].items(), 1)]
    plan += designs.sheet_plan(model, sh.title_lines) + [('S-501' if len(model['details']) < 101 else 'S-901', 'Member schedule', ('members',))]; twice = [n for n, k in Counter(q[0] for q in plan).items() if k > 1]
    if twice:
        raise DrawingError('Two sheets would carry the same number: ' + ', '.join(twice))
    return plan


def guard_drawn(package, reg):
    """Stops when a member or an opening of the package is on no plan or elevation."""
    drawn = set().union(*reg.drawn.values()) if reg.drawn else set(); lost = [m for m in package['physical']['members'] if m['id'] not in drawn]; holes = [o['id'] for o in package['physical'].get('openings', []) if o['id'] not in drawn]
    if lost:
        raise DrawingError('%d members are on no plan or elevation: %s; first: %s' % (len(lost), ', '.join('%d x %s' % (n, r) for r, n in sorted(Counter(role(m) for m in lost).items())), ', '.join(m['id'] for m in lost[:8])))
    if holes:
        raise DrawingError('Openings on no elevation: ' + ', '.join(holes))


def generate(package, state, dest):
    if not is_native_cfs(package):
        raise ValueError('The native CFS drawing set needs a CFS package with a recorded physical design')
    dest = Path(dest); dest.mkdir(parents=True, exist_ok=True); reg = Register(); model = drawing_model(package, reg); building = portal if model['kind'] == 'portal' else wall; sh = Sheets(package, state, dest)
    plan = sheet_plan(package, model, sh, reg); members = member_table(package, model, reg); reg.sheets = plan
    listed = [(n, t) for number, title, what in plan for n, t in ([(number, title)] if what[0] not in ('schedule', 'members') else sh.table_sheets(number, members if what[0] == 'members' else model['schedules'][what[1]]))]
    listed[1:1] = scope.list_sheets(sh, listed); table = next((n for n, _t, what in plan if what == ('schedule', designs.KEY)), None)
    scope.draw_cover(sh, package, model, listed, reg)
    for number, title, what in plan[1:]:
        if what[0] == 'schedule':
            sh.table(number, model['schedules'][what[1]], what[1])
        elif what[0] == 'members':
            sh.table(number, members, 'members')
        elif what[0] == 'detail':
            det = what[1]; draw_detail(sh, package, model, dict(det, note=designs.note(det, table, reg)) if det['design'] else det, number, reg)
        else:
            sh.start(number, title)
            if what[0] == 'scope':
                scope.draw_scope(sh, package, reg)
            else:
                building.draw(sh, package, model, number, title, what, reg)
    if [r['number'] for r in sh.rows] != [n for n, _t in listed]:
        raise DrawingError('The drawing list is not the list of the sheets: ' + ', '.join(sorted({r['number'] for r in sh.rows} ^ {n for n, _t in listed})[:12]))
    guard_drawn(package, reg); guard_records(package, sh.cells); sh.close(); sh.c.save()
    return manifests(package, state, dest, model, sh, reg)


def manifests(package, state, dest, model, sh, reg):
    """Writes the register of what was drawn and the manifest of the drawing set; returns the manifest."""
    pdf = dest / 'drawings.pdf'
    model_out = dict(schema='steltic.cfs_drawing_model', version=1, building_id=package['building_id'], source_model_sha256=fingerprint(package),
                     levels=model['levels'], wall_types=model['wall_types'], strap_types=model['strap_types'], names=NAMES, marks=model['marks'], details=[{k: v for k, v in d.items() if k != 'designs'} for d in model['details']],
                     wall_lines=[dict(key=w['key'], label=w['label'], direction=w['direction'], pos_in=w['pos_in'], start_in=w['start_in'], length_in=w['length_in'], grid=w['grid']) for w in model['wall_lines'].values()],
                     sheets=sh.rows, cells=sh.cells, dimensions=sh.dimensions, values=reg.values, designs=reg.designs, members_drawn={n: sorted(v) for n, v in sorted(reg.drawn.items())}, missing=reg.missing)
    model_out['kind'] = model['kind']
    if model['kind'] == 'portal':
        pm = model['portal']
        model_out['portal'] = dict(frame_types=[dict(mark=t['mark'], frames=t['frames'], label=t['label']) for t in pm['types']], column_x_in=pm['column_x'], frame_y_in=pm['y'],
                                   lines=[dict(kind=l['kind'], profile=l['profile'], members=l['members']) for l in pm['lines']], straps=len(pm['straps']))
    write_json(dest / 'cfs_drawing_model.json', model_out)
    report = dict(schema='steltic.drawing_set', revision=state['revision'], building_id=package['building_id'], source_model_sha256=fingerprint(package),
                  decision_state_sha256=fingerprint({k: v for k, v in state.items() if k not in ('sheets', 'artifacts')}),
                  drawing_status=state['drawing_status'], can_generate=True, open_requests=0, representation='cfs_native_physical_geometry',
                  counts=dict(members=len(package['physical']['members']), connections=len(package['physical']['connections']), sheets=len(sh.rows)),
                  sheets=sh.rows, dimensions=sh.dimensions, model_sha256=fingerprint(model_out),
                  pdf_sha256=hashlib.sha256(pdf.read_bytes()).hexdigest(),
                  artifacts=['drawings.pdf', 'drawing_manifest.json', 'cfs_drawing_model.json'],
                  limits=['Design coordination drawings: worklines and selected components, not shop details.', 'Not for construction; to be checked and sealed by a licensed engineer.'])
    write_json(dest / 'drawing_manifest.json', report)
    return report
