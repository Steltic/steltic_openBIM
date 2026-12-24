"""Small fictional buildings for the tests of the native CFS drawing set, written as BIM packages.

``split_level_building`` is a two-storey wall building on a slope.  The south half stands on a garden slab, the north half
starts one storey higher; the east and west walls therefore consist of two wall lines on one axis.  X-direction lines are
strap braced, Y-direction lines are sheathed.  All numbers in its records are made up; it is no design.
``write_job`` puts a package into a job folder, with the calculation package and the report that a delivery reads.
"""
import copy
import hashlib
import html
import json
import math
from pathlib import Path

from steltic_openbim.bim_assemblies import fingerprint

LEVELS = ((0, 'Garden slab', 0.0), (1, 'Entrance level', 114.0), (2, 'Roof bearing', 228.0), (3, 'High eave', 282.0))
WIDTH, SPLIT, DEPTH = 30.0, 20.0, 36.0                       # building width, line between the halves, building depth (ft)
STUD, PACK, LIGHT_PACK, TRACK, UPPER_TRACK = '600S162-54', '600S250-97', '600S200-68', '600T200-97', '600T150-54'
JOIST, HEAVY_JOIST, TRUSS, PLATE = '1000S200-68', '1000S250-97', '350S162-54', 'PL2X54'
UP, EAST, NORTH = [0.0, 0.0, 1.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]
WINDOWS = {('X:S', 1): (162.0, 198.0), ('X:N', 2): (162.0, 198.0)}      # openings by wall line and storey: from, to (in.); sill 36 in., head 84 in. above the floor


def channel(name, d, b, t, lip=0.5):
    return dict(id=name, designation=name, family='channel', lip_inside=True, status='declared', dimensions=dict(d=d, b=b, t=t, r=2 * t, lip=lip))


def plain(name, family, **dimensions):
    return dict(id=name, designation=name, family=family, status='declared', dimensions=dimensions)


def record(table, name, **data):
    return dict(id='%s/%s' % (table, name), table=table, waived=False, source_pointer='/%s/0' % table, data=dict(dict(id=name), **data))


def check(limit_state, demand, capacity, unit=None):
    return dict(dict(limit_state=limit_state, demand=demand, capacity=capacity, DC=round(demand / capacity, 3)), **(dict(unit=unit) if unit else {}))


def selected_parts(key, storey):
    """Selected parts of one wall line in one storey; the upper storey is lighter than the lower one."""
    low, name = storey == 1, key.replace(':', '-')
    st = dict(track=dict(section=TRACK if low else UPPER_TRACK, material='ST50'), stud=dict(section=STUD, material='ST50', spacing_in=24.0, n=1), segment_stud=dict(section=STUD, material='ST50'),
              chord=dict(n=4 if low else 2, section=PACK if low else LIGHT_PACK, material='ST50', record='studs/chord-%s-s%d' % (name, storey)),
              rod=dict(d_in=1.0 if low else 0.625, material='ROD', record='holddowns/hd-%s' % name))
    if key.startswith('X'):
        st['segments_ft'] = [[2.0, 12.0], [18.0, 28.0]] if low or key == 'X:N' else [[4.0, 12.0], [18.0, 26.0]]
        st['strap'] = dict(material='STRAP', width_in=4.5, t_in=0.0566, faces=1, n_strap=14, n_gusset=16, screw='No. 10', gusset=dict(t_in=0.0713, material='ST50'), record='wall_lines/wall-%s-s%d' % (name, storey))
    else:
        start = 0.0 if key.endswith('S') else SPLIT
        st['segments_ft'] = [[start + 1.0, start + 7.0], [start + 10.5, start + 15.0]]
        st['sheathing'] = dict(material='PANEL', thickness_in=0.4375, faces=1, edge_in=2.5, field_in=12.0, screw='No. 8', record='wall_lines/wall-%s-s%d' % (name, storey))
    if storey == (2 if key.endswith('N') else 1):
        st['anchor'] = dict(d_in=0.625, material='ANCHOR', spacing_in=17.142857, record='anchorage/anch-%s' % name)
        if key == 'X:S':
            st['anchor'].update(stations=[6.0, 18.0, 30.0], basis='7 in each 10 ft bay, elsewhere at 48 in. o.c.')
    return st


def wall_lines():
    out = {}
    for name, pos in (('S', 0.0), ('M', SPLIT), ('N', DEPTH)):
        out['X:' + name] = dict(direction='X', pos_ft=pos, start_ft=0.0, end_ft=WIDTH)
    for name, pos in (('W', 0.0), ('E', WIDTH)):
        out['Y:%s/S' % name] = dict(direction='Y', pos_ft=pos, start_ft=0.0, end_ft=SPLIT)
        out['Y:%s/N' % name] = dict(direction='Y', pos_ft=pos, start_ft=SPLIT, end_ft=DEPTH)
    for key, line in out.items():
        line.update(analysis_line=key, grid=True, stories={str(k): selected_parts(key, k) for k in ((2,) if key.endswith('N') else (1, 2))})
    return out


def wall_steel(lines):
    """Tracks, studs, chord studs, rods, straps and sheathing panels of every wall line."""
    members, panels = [], []
    for key, line in lines.items():
        across = line['direction'] == 'X'; pos, a, b = line['pos_ft'] * 12, line['start_ft'] * 12, line['end_ft'] * 12
        for ks, st in line['stories'].items():
            k = int(ks); z0, z1 = LEVELS[k - 1][2], LEVELS[k][2]; name = 'W:%s:S%d' % (key, k); along = EAST if across else NORTH

            def at(s, z):
                return [s, pos, z] if across else [pos, s, z]

            def add(tag, kind, role, start, end, profile, local_y, record=None, **more):
                members.append(dict(id=tag if tag.startswith('B:') else '%s:%s' % (name, tag), kind=kind, role=role, axis=[start, end], profile_id=profile, material_id='ST50', local_y=list(local_y), wall_line=key, storey=k, level=k - 1,
                                    design_record_ids=[record] if record else [], **more))
            add('BT', 'bottom_track', 'bottom track', at(a, z0), at(b, z0), st['track']['section'], UP)
            add('TT', 'top_track', 'top track', at(a, z1), at(b, z1), st['track']['section'], [0.0, 0.0, -1.0])
            lo, hi = WINDOWS.get((key, k), (0.0, 0.0))
            for i in range(int((b - a) // 24) + 1):
                if not lo < a + 24 * i < hi:
                    add('ST%02d' % i, 'stud', 'stud', at(a + 24 * i, z0), at(a + 24 * i, z1), STUD, along)
            if hi:
                add('JA', 'stud', 'jamb stud', at(lo, z0), at(lo, z1), STUD, along); add('JB', 'stud', 'jamb stud', at(hi, z0), at(hi, z1), STUD, along)
                add('HD', 'header', 'header', at(lo, z0 + 88.0), at(hi, z0 + 88.0), STUD, UP)
            for g, (p, q) in enumerate(st['segments_ft'], 1):
                for end, s in (('A', p * 12), ('B', q * 12)):
                    add('CH%d%s' % (g, end), 'stud', 'chord stud', at(s, z0), at(s, z1), st['chord']['section'], along, st['chord']['record'])
                    add('R%d%s' % (g, end), 'tie_rod', 'continuous tie-down rod', at(s, z0), at(s, z1), 'ROD-%g' % st['rod']['d_in'], along, st['rod']['record'])
                if 'strap' in st:
                    for d, (s, t) in (('U', (p, q)), ('D', (q, p))):
                        run, rise = 12 * (t - s), z1 - z0; length = math.hypot(run, rise)
                        add('B:%s:S%d:G%d:F1%s' % (key, k, g, d), 'strap', 'tension strap', at(s * 12, z0), at(t * 12, z1), 'STRAP4.5X54', [-rise / length, 0.0, run / length], st['strap']['record'], segment=g, face='+')
                else:
                    panels.append(dict(id='P:%s:S%d:G%d:+' % (key, k, g), kind='wall_sheathing', wall_line=key, storey=k, segment=g, face='+', thickness=0.4375, material_id='PANEL', level=k - 1, design_record_ids=[st['sheathing']['record']],
                                       vertices=[at(p * 12, z0), at(q * 12, z0), at(q * 12, z1), at(p * 12, z1)]))
    return members, panels


def other_steel():
    """Members that no wall schedule selects: pieces shared by two wall lines, joists, trusses and blocks."""
    out = []

    def add(name, kind, role, start, end, profile, local_y, **more):
        out.append(dict(id=name, kind=kind, role=role, axis=[list(start), list(end)], profile_id=profile, material_id='ST50', local_y=list(local_y), **more))
    slope = math.hypot(432.0, 54.0)
    for name, x in (('W', 0.0), ('E', 360.0)):                # recorded for the south line; two of them run over both, one lies in the north half
        here = dict(wall_line='Y:%s/S' % name, storey=2, level=2)
        add('RW:%s:TT' % name, 'top_track', 'rake wall sloped top track', (x, 0.0, 228.0), (x, 432.0, 282.0), UPPER_TRACK, [0.0, 54.0 / slope, -432.0 / slope], **here)
        add('L2:%s:DS' % name, 'drag_strap', 'drag strap on the top track', (x, 0.0, 228.1), (x, 432.0, 228.1), PLATE, EAST, **here)
        add('L2:%s:FM' % name, 'floor_member', 'floor member at the wall', (x, 260.0, 233.0), (x, 300.0, 233.0), JOIST, EAST, **here)
        for i in range(1, 9):
            add('RW:%s:ST%d' % (name, i), 'stud', 'rake wall stud', (x, 48.0 * i, 228.0), (x, 48.0 * i, 228.0 + 6.0 * i), STUD, NORTH, wall_line='Y:%s/%s' % (name, 'S' if i <= 5 else 'N'), storey=2, level=2)
    for i in range(1, 22):                                    # floor joists over the south half; heavier ones in one part of the width
        x = 16.0 * i; heavy = 120.0 < x < 200.0
        add('J1:%02d' % i, 'joist', 'floor joist', (x, 0.0, 109.0), (x, 240.0, 109.0), HEAVY_JOIST if heavy else JOIST, EAST, level=1, zone='Z2' if heavy else 'Z1')
    for i in range(1, 8):                                     # a platform above the entrance: a second framed area of level 2
        add('PL:%02d' % i, 'joist', 'platform joist', (180.0 + 16.0 * i, 240.0, 223.0), (180.0 + 16.0 * i, 432.0, 223.0), JOIST, EAST, level=2, zone='P1')
    for i in range(1, 15):
        x = 24.0 * i
        add('T%02d:TC' % i, 'joist', 'roof truss top chord', (x, 0.0, 234.0), (x, 432.0, 288.0), TRUSS, EAST, level=2, zone='R1')
        add('T%02d:BC' % i, 'joist', 'roof truss bottom chord', (x, 0.0, 230.0), (x, 432.0, 230.0), TRUSS, EAST, level=2, zone='R1')
        add('T%02d:EV' % i, 'truss_web', 'roof truss end vertical', (x, 431.0, 230.0), (x, 431.0, 288.0), TRUSS, EAST, level=2)
    for i in range(1, 5):
        add('BL%d' % i, 'brace_block', 'block between truss bottom chords', (24.0 * i, 200.0, 230.0), (24.0 * i + 24.0, 200.0, 230.0), TRUSS, NORTH, level=2)
    return out


def floors():
    deck = dict(material='DECK', thickness_in=0.71875, records=['diaphragms/dia-1']); joist = lambda **k: dict(k, material='ST50')
    return [dict(level=1, kind='floor', sheathing=deck, zones=[dict(id='Z1', span='Y', x_ft=[0.0, 30.0], y_ft=[0.0, 20.0], joist=joist(section=JOIST, spacing_in=16.0, record='framing/joist-1')),
                                                              dict(id='Z2', span='Y', x_ft=[10.0, 17.0], y_ft=[0.0, 20.0], joist=joist(section=HEAVY_JOIST, spacing_in=16.0, record='framing/joist-1'))]),
            dict(level=2, kind='roof', sheathing=deck, zones=[dict(id='R1', span='Y', x_ft=[0.0, 30.0], y_ft=[0.0, 36.0], joist=joist(designation='Truss R1', spacing_in=24.0, record='framing/truss-1'))]),
            dict(level=2, kind='floor', sheathing=deck, zones=[dict(id='P1', span='Y', x_ft=[15.0, 25.0], y_ft=[20.0, 36.0], joist=joist(section=JOIST, spacing_in=16.0, record='framing/joist-1'))])]


def design_records(lines):
    out = []
    for key, line in lines.items():
        name, label, first = key.replace(':', '-'), key[2:], min(int(k) for k in line['stories'])
        for ks, st in line['stories'].items():
            k = int(ks); shear, axial, resistance = (700.0, 31.0, 50.0) if k == 1 else (340.0, 12.5, 25.0); drift = dict(check('storey drift ratio', 0.0205, 0.025), DC=0.82)
            out.append(record('wall_lines', 'wall-%s-s%d' % (name, k), line=label, story=k, v_design_plf=shear, vn_plf=1666.7, capacity=1000.0, DC=0.82, limit_state='in-plane shear; drift governs the stiffness', checks=[check('in-plane shear, seismic', shear, 1000.0, 'lb/ft'), drift]))
            out.append(record('studs', 'chord-%s-s%d' % (name, k), **dict(where='line %s, storey %d, each segment end' % (label, k)) if k == 1 else dict(line=label, stories=[k]), section='%d x %s' % (st['chord']['n'], st['chord']['section']), bracing_assumption='sheathing braced', P_design_kip=axial, capacity=resistance,
                              DC=axial / resistance, checks=[check('compression', axial, resistance, 'kip')]))
        by = {'1': 31.4, '2': 12.7} if first == 1 else {'2': 12.7}; tension = max(by.values())
        out.append(record('holddowns', 'hd-%s' % name, line=label, T_design_kip=tension, T_design_by_story_kip=by, capacity=40.0, DC=round(tension / 40.0, 3), checks=[check('rod tension', tension, 40.0, 'kip')]))
        out.append(record('anchorage', 'anch-%s' % name, line=label, v_design_plf=700.0, v_capacity_plf=900.0, T_design_kip=tension, DC=0.845, checks=[check('track bearing at the anchor', 1.69, 2.0, 'kip')]))
        out.append(record('drift_table', name, direction=key[0], line=label, story=first, drift_amplified=0.0205, limit=0.025, theta=0.031, theta_max=0.143, ok=True))
    out += [record('collectors', 'col-W', line='W/S', where='roof bearing level', selection='drag strap 2 in. x 0.0566 in. on the top track', F_design_kip=3.3, capacity=5.1, DC=0.71, checks=[check('screws in shear', 3.62, 5.1, 'kip')]),
            record('diaphragms', 'dia-1', where='floor at the entrance level', selection='23/32 in. panel, No. 8 screws at 6 in. o.c.', Fpx_kip=9.4, v_design_plf=347.0, capacity=499.0, demand=433.7, DC=0.869,
                   checks=[check('panel shear', 347.0, 499.0, 'lb/ft'), check('edge screws into the blocking', 433.7, 499.0, 'lb/ft')]),
            record('framing', 'joist-1', member='floor joist', where='south half, entrance level', section='%s at 16 in. o.c.' % JOIST, span_ft=20.0, limit_state='flexure', DC=0.61, checks=[check('flexure', 61.0, 100.0, 'kip-in.')]),
            record('framing', 'truss-1', member='roof truss', where='whole roof', section='Truss R1 at 24 in. o.c.', span_ft=36.0, limit_state='chord force and moment', DC=0.7, checks=[dict(limit_state='chord force and moment', DC=0.7)]),
            record('connections', 'conn-1', type='stud to track', components='No. 8 screws, one in each flange', demand=0.2, capacity=0.5, DC=0.4),
            record('materials', 'mat-1', item='Studs, tracks and joists', spec='ASTM A1003 ST50H', strength='Fy = 50 ksi', used='all framing')]
    return out


def complete(package):
    """Adds what a package needs to be accepted for a delivery: one designed connection, joints, the use of every record and the source."""
    ph, records = package['physical'], package['design_records']; count = {}
    for r in records:
        r['source_pointer'] = '/%s/%d' % (r['table'], count.get(r['table'], 0)); count[r['table']] = count.get(r['table'], 0) + 1
    screw = lambda name, y, way: dict(id=name, kind='screw', material_id='SCREW', parameters=dict(role='stud flange to track flange', size='No. 8'), geometry=dict(type='cylinder', origin=[0.8, y, 1.0], axis=[0.0, way, 0.0], length=0.5, radius=0.082, segments=6))
    end_screw = lambda i: dict(id='screw-%d' % i, kind='screw', material_id='SCREW', parameters=dict(role='strap to gusset plate', size='No. 10'), geometry=dict(type='cylinder', origin=[2.0 + i // 2, 1.4 * (i % 2) - 0.7, 0.3], axis=[0.0, 0.0, -1.0], length=0.6, radius=0.095, segments=6))
    ph['assemblies'] += [dict(id='STUD-TRACK', parts=[screw('screw-a', 3.2, -1.0), screw('screw-b', -3.2, 1.0)], source_record_ids=['connections/conn-1'], receivers=[dict(id='stud', kind='member', axis=[[0.0, 0.0, 0.0], [0.0, 0.0, 114.0]])], basis='one screw through each flange'),
                         dict(id='STRAP-END', parts=[end_screw(i) for i in range(14)], source_record_ids=[], receivers=[dict(id='strap', kind='member', axis=[[0.0, 0.0, 0.0], [60.0, 0.0, 0.0]])], basis='screws of one strap end')]
    for template in ph['assemblies']:
        template['revision'] = fingerprint(template)

    def connect(name, m, joint, template, origin, x, y, family, records, receiver):
        ph['connections'].append(dict(id=name, joint_id=joint, scope='designed', status='declared', family=family, level=m['level'], declaration_source='test', design_record_ids=records, parts=[],
                                      assembly_instance=dict(template_id=template['id'], revision=template['revision'], origin=list(origin), x_axis=list(x), y_axis=list(y), bindings={receiver: m['id']})))
    for m in ph['members']:
        for i, end in enumerate(('start', 'end')):
            joint = '%s:%s' % (m['id'], end); ph['joints'].append(dict(id=joint, status='declared', level=m.get('level'), declaration_source='test', point=m['axis'][i], member_ends=[dict(member_id=m['id'], end=end)]))
            if m['kind'] == 'strap':
                a, b = m['axis'][i], m['axis'][1 - i]
                connect('C:%s:%s' % (m['id'], 'AB'[i]), m, joint, ph['assemblies'][1], a, [(q - p) / math.dist(a, b) for p, q in zip(a, b)], m['local_y'], 'strap end connection', list(m['design_record_ids']), 'strap')
            elif m['role'] == 'stud' and not i:
                x = EAST if m['wall_line'].startswith('X') else NORTH; y = NORTH if x is EAST else [-1.0, 0.0, 0.0]
                connect('C:' + m['id'], m, joint, ph['assemblies'][0], m['axis'][0], x, y, 'stud-to-track fastening', ['connections/conn-1'], 'stud')
            else:
                ph['joint_dispositions'].append(dict(joint_id=joint, reason='joint of a fictional building'))
    linked = {r for k in ('members', 'panels', 'connections') for e in ph[k] for r in e['design_record_ids']}
    ph['record_dispositions'] = [dict(record_id=r['id'], status='covered_by_assembly', reason='typical record of a fictional building', entity_ids=[ph['members'][0]['id']]) for r in records if r['id'] not in linked]
    ph['coverage'] = {k: dict(complete=True, basis='fictional building') for k in ('primary_members', 'secondary_members', 'openings', 'connections')}
    package.update(schema_version='1.0', units=dict(length='in', force='kip', stress='ksi'), required=True, source_findings=[], layout_evidence={}, analysis=dict(nodes=[], elements=[]), readiness=dict(status='ready', findings=[], counts={}),
                   provenance=dict(module='CFS', mode='model_only_replay', producer_revision=None, analysis_executed=False, package_file='calc_package_cfs.json', engine_files={}, source_files={}))
    return package


def write_job(folder, package):
    """Writes the job folder of a package: design/calc_package_cfs.json, report.html with a row for every record, design/bim_package.json."""
    folder = Path(folder); (folder / 'design').mkdir(parents=True); tables, rows = {}, []
    for r in package['design_records']:
        tables.setdefault(r['table'], []).append(r['data']); cells = []
        for v in r['data'].values():
            cells += ['%.*f' % (n, v) for n in (0, 1, 2)] if isinstance(v, (int, float)) and not isinstance(v, bool) else [str(v)]
        rows.append('<tr>%s</tr>' % ''.join('<td>%s</td>' % html.escape(c) for c in cells))
    calculation = folder / 'design' / package['provenance']['package_file']; calculation.write_text(json.dumps(tables), encoding='utf-8')
    package['provenance']['source_files']['design/' + calculation.name] = hashlib.sha256(calculation.read_bytes()).hexdigest()
    (folder / 'report.html').write_text('<h1>%s</h1><table>%s</table>' % (package['building_id'], ''.join(rows)), encoding='utf-8')
    (folder / 'design' / 'bim_package.json').write_text(json.dumps(package), encoding='utf-8')
    return folder


def split_level_building(change=None):
    """The package.  ``change(package)`` may alter its parts and records before joints, connections and the use of the records are added."""
    lines = wall_lines(); members, panels = wall_steel(lines); members += other_steel()
    for m in members:
        m.setdefault('design_record_ids', []); m.update(status='declared', analysis_ids=[], end_offsets=[[0.0, 0.0, 0.0], [0.0, 0.0, 0.0]], reference_line='centre of the web', declaration_source='test')
    panels.append(dict(id='CEIL:1', kind='ceiling_strip', role='horizontal strip under the trusses', level=2, thickness=0.46875, material_id='PANEL', fastener_schedule='No. 8 at 6 in.',
                       vertices=[[24.0, 24.0, 230.0], [150.0, 24.0, 230.0], [150.0, 120.0, 230.0], [24.0, 120.0, 230.0]]))
    openings = [dict(id='O:%s:1' % key, kind='window', wall_line=key, storey=k, level=k - 1, host_id='W:%s:S%d:BT' % (key, k), vertices=[[s, 12 * lines[key]['pos_ft'], LEVELS[k - 1][2] + z] for s, z in ((lo, 36.0), (hi, 36.0), (hi, 84.0), (lo, 84.0))])
                for (key, k), (lo, hi) in WINDOWS.items()]
    for p in panels + openings:
        p.setdefault('design_record_ids', []); p.update(status='declared', declaration_source='test')
    profiles = [channel(STUD, 6.0, 1.625, 0.0566), channel(PACK, 6.0, 2.5, 0.1017), channel(LIGHT_PACK, 6.0, 2.0, 0.0713), channel(TRACK, 6.2, 2.0, 0.1017, 0.0), channel(UPPER_TRACK, 6.1, 1.5, 0.0566, 0.0), channel(JOIST, 10.0, 2.0, 0.0713),
                channel(HEAVY_JOIST, 10.0, 2.5, 0.1017), channel(TRUSS, 3.5, 1.625, 0.0566), plain(PLATE, 'flat', width=2.0, thickness=0.0566), plain('STRAP4.5X54', 'flat', width=4.5, thickness=0.0566), plain('ROD-1', 'round', d=1.0), plain('ROD-0.625', 'round', d=0.625)]
    text = dict(ST50='ASTM A1003 ST50H', STRAP='ASTM A1003 ST50H', ROD='ASTM A449', SCREW='ASTM C1513', ANCHOR='ASTM F1554 Grade 36', PANEL='7/16 in. rated wood panel', DECK='23/32 in. rated wood panel'); materials = [dict(id=k, specification=v, status='declared') for k, v in text.items()]
    grids = [dict(id='G%d' % i, label=str(i), direction='V', points_in=[[0.0, y, 0.0], [360.0, y, 0.0]]) for i, y in enumerate((0.0, 240.0, 432.0), 1)] + [dict(id='G' + n, label=n, direction='U', points_in=[[x, 0.0, 0.0], [x, 432.0, 0.0]]) for n, x in (('A', 0.0), ('B', 360.0))]
    package = dict(schema='steltic.bim_package', module='CFS', building_id='FICTIONAL_HILLSIDE_HOUSE', reference_system=dict(basis='fictional', grids=grids, levels=[dict(level=i, name=n, elevation_in=z) for i, n, z in LEVELS]),
                   design_context=dict(code='none, fictional building', physical_design=dict(schema='steltic.cfs_physical_design', kind='wall', wall_lines=lines, floors=floors(), materials={m['id']: m for m in materials})), design_records=design_records(lines),
                   physical=dict(members=members, panels=panels, openings=openings, profiles=profiles, materials=materials, connections=[], assemblies=[], joints=[], joint_dispositions=[], coverage={}, interfaces=[], analysis_only=[]))
    package = copy.deepcopy(package)                          # no two parts of the package are the same object
    if change:
        change(package)
    return copy.deepcopy(complete(package))
