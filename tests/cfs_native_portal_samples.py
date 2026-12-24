"""A small fictional portal building for the tests of the native CFS drawing set, written as a BIM package.

``open_shed``: five frames at 20 ft with three column lines and a single roof slope.  It has a framed end wall with a door, a
door in one side wall, heavier purlins in the end bays, bracing on an interior column line and stronger bases at frame 3.
All numbers in its records are made up; it is no design.
"""
import copy
import math

from cfs_native_samples import EAST, NORTH, UP, channel, plain, record, write_job
from steltic_openbim.bim_assemblies import fingerprint

FRAMES, COLUMNS = [240.0 * i for i in range(5)], (0.0, 240.0, 480.0)         # frame lines along y, column lines along x (in.)
EAVE, HIGH, CUT, LAP = 144.0, 168.0, 4.0, 18.0                               # level of the low and the high eave, column cut below the rafter, purlin lap past a frame
COLUMN, RAFTER, ZEE, HEAVY_ZEE, STRAP, POST, ANGLE = '2x800S200-97', '1000S250-97', '800Z250-54', '800Z250-97', 'STRAP4X54', '600S200-68', 'BR2X68'
DOWN_SLOPE = math.hypot(480.0, 24.0)


def roof(x):
    return EAVE + (HIGH - EAVE) * x / COLUMNS[-1]


def steel():
    out = []

    def add(name, kind, role, start, end, profile, local_y, records=(), **more):
        out.append(dict(id=name, kind=kind, role=role, axis=[list(start), list(end)], profile_id=profile, material_id='ST50', local_y=list(local_y), design_record_ids=list(records), status='declared', level=0, analysis_ids=[],
                        end_offsets=[[0.0, 0.0, 0.0], [0.0, 0.0, 0.0]], reference_line='centroid', declaration_source='test', **more))
    for f, y in enumerate(FRAMES, 1):
        for n, x in zip('ABC', COLUMNS):
            add('F%d:C%s' % (f, n), 'column', 'portal column', (x, y, 0.0), (x, y, roof(x) - CUT), COLUMN, NORTH, ['members/col'], frame=f)
        add('F%d:R' % f, 'rafter', 'portal rafter', (0.0, y, EAVE), (480.0, y, HIGH), RAFTER, NORTH, ['members/raf'], frame=f)
    for bay, (a, b) in enumerate(zip(FRAMES, FRAMES[1:]), 1):
        lo, hi = a - (LAP if bay > 1 else 0.0), b + (LAP if bay < 4 else 0.0)
        for i, x in enumerate((40.0, 140.0, 240.0, 340.0, 440.0), 1):
            add('P%d:%d' % (i, bay), 'purlin', 'roof purlin', (x, lo, roof(x) + 9.0), (x, hi, roof(x) + 9.0), HEAVY_ZEE if bay in (1, 4) and i > 1 else ZEE, EAST, ['schedules/purlins'], host_line=1, line=i, bay=bay)
        for side, x in ((1, -8.0), (2, 488.0)):
            for i, z in enumerate((36.0, 96.0), 1):
                if (side, i, bay) != (1, 1, 2):               # the lower girt stops at the door
                    add('G%d%d:%d' % (side, i, bay), 'girt', 'wall girt', (x, a, z), (x, b, z), ZEE, UP, ['schedules/purlins'], host_line=side, line=i, bay=bay)
    for bay, x, plane in ((1, 0.0, 'wall'), (2, 240.0, 'wall'), (1, None, 'roof')):
        a, b = FRAMES[bay - 1], FRAMES[bay]
        for n, (p, q) in enumerate((((x, a, 0.0), (x, b, 130.0)), ((x, b, 0.0), (x, a, 130.0))) if plane == 'wall' else (((0.0, a, EAVE), (240.0, b, roof(240.0))), ((240.0, a, roof(240.0)), (0.0, b, EAVE)))):
            d = [v - u for u, v in zip(p, q)]; L = math.dist(p, q); y = [0.0, -d[2] / L, d[1] / L] if plane == 'wall' else [-d[1] / math.hypot(d[0], d[1]), d[0] / math.hypot(d[0], d[1]), 0.0]
            add('B%s%d:%d' % (plane[0], int(x or 0), n), 'strap', '%s bracing strap' % plane, p, q, STRAP, y, ['schedules/purlins'], plane=plane, bay=bay, host_line=1)
    add('S1', 'strut', 'longitudinal strut', (240.0, 240.0, 150.0), (240.0, 480.0, 150.0), POST, UP, bay=2)
    for flange, dz in (('outer', 4.0), ('inner', -4.0)):
        add('BR:' + flange, 'bridging', 'purlin brace line', (40.0, 120.0, roof(40.0) + 9.0 + dz), (440.0, 120.0, roof(440.0) + 9.0 + dz), STRAP, NORTH, plane='roof', flange=flange)
    for n, x in (('1', 160.0), ('2', 320.0)):                  # end wall at frame line 1
        add('EW:P' + n, 'post', 'end-wall post', (x, 0.0, 0.0), (x, 0.0, roof(x) - 6.0), POST, NORTH, plane='endwall')
    add('EW:G1', 'beam', 'end-wall girt', (0.0, 0.0, 84.0), (160.0, 0.0, 84.0), ZEE, UP, plane='endwall'); add('EW:G2', 'beam', 'end-wall girt', (320.0, 0.0, 84.0), (480.0, 0.0, 84.0), ZEE, UP, plane='endwall')
    add('EW:H', 'beam', 'door header', (160.0, 0.0, 124.0), (320.0, 0.0, 124.0), POST, UP, plane='endwall')
    L = math.hypot(160.0, 84.0); add('EW:S', 'strap', 'end-wall strap', (320.0, 0.0, 0.0), (480.0, 0.0, 84.0), STRAP, [-84.0 / L, 0.0, 160.0 / L], plane='endwall')
    for n, y in (('1', 340.0), ('2', 380.0)):                  # door in the side wall on column line A
        add('DW:J' + n, 'post', 'door jamb', (0.0, y, 0.0), (0.0, y, 96.0), POST, EAST)
    add('DW:H', 'beam', 'door head', (0.0, 340.0, 86.0), (0.0, 380.0, 86.0), POST, UP)
    return out


def box(name, kind, origin, size, role, material='A36', **frame):
    return dict(id=name, kind=kind, material_id=material, parameters=dict(role=role), geometry=dict(dict(type='box', origin=list(origin), size=list(size), x_axis=[1.0, 0.0, 0.0], y_axis=[0.0, 1.0, 0.0]), **frame))


def rod(name, kind, origin, axis, length, radius, role, material, size=None):
    return dict(id=name, kind=kind, material_id=material, parameters=dict(dict(role=role), **(dict(size=size) if size else {})), geometry=dict(type='cylinder', origin=list(origin), axis=list(axis), length=length, radius=radius, segments=8))


def assemblies():
    """Column base (light and strong) and purlin support (at the first frame with two screws more); local x is global x, local z is up."""
    def base(t, bolts):
        return [box('plate', 'base_plate', (-7.0, -6.0, -t), (14.0, 12.0, t), 'base plate')] + [rod('rod%d' % i, 'anchor_rod', (x, y, 3.0), (0.0, 0.0, -1.0), 15.0, 0.375, 'anchor rod', 'F1554') for i, (x, y) in enumerate(bolts)]

    def support(screws):
        turned = dict(x_axis=[math.sqrt(0.5), 0.0, -math.sqrt(0.5)], y_axis=[0.0, 1.0, 0.0])
        return [box('cleat', 'cleat_plate', (-3.0, -0.125, -9.0), (6.0, 0.25, 12.0), 'support cleat'), box('brace', 'flange_brace', (3.0, 1.0, -4.0), (20.0, 2.0, 0.0713), 'flange brace', 'ST50', **turned)] + [
            rod('s%d' % i, 'screw', (-2.0 + i, 0.6, -2.0), (0.0, -1.0, 0.0), 0.8, 0.108, 'purlin to cleat', 'C1513', 'No. 12') for i in range(screws)]
    return [dict(id=k, parts=v, basis=b, source_record_ids=['anchorage/base' if k[0] == 'B' else 'schedules/purlins'], receivers=[dict(id=i, kind='member', axis=a) for i, a in ((('column', [[0.0, 0.0, 0.0], [0.0, 0.0, 100.0]]),) if k[0] == 'B' else (('purlin', [[0.0, 0.0, 0.0], [0.0, 100.0, 0.0]]), ('rafter', [[-10.0, 0.0, -9.5], [10.0, 0.0, -8.5]])))]) for k, v, b in (
        ('BASE', base(0.5, ((0.0, -4.0), (0.0, 4.0))), 'pinned base'), ('BASE-S', base(0.75, ((-5.0, -4.0), (-5.0, 4.0), (5.0, -4.0), (5.0, 4.0))), 'strong base'), ('SUP', support(4), 'purlin support'), ('SUP-1', support(6), 'purlin support at the end wall'))]


def connections(members):
    out = []

    def add(name, template, origin, bindings, family, records, joint, **more):
        out.append(dict(dict(id=name, joint_id=joint, scope='designed', status='declared', family=family, level=0, declaration_source='test', design_record_ids=records, parts=[]), **more))
        if template:
            out[-1]['assembly_instance'] = dict(template_id=template, revision=template, origin=list(origin), x_axis=list(EAST), y_axis=list(NORTH), bindings=bindings)
    for m in members:
        if m['kind'] == 'column':
            add('C:%s' % m['id'], 'BASE-S' if m['frame'] == 3 else 'BASE', m['axis'][0], dict(column=m['id']), 'column base', ['anchorage/base'], m['id'] + ':start')
        elif m['kind'] == 'purlin':
            y = FRAMES[m['bay'] - 1]; add('C:%s' % m['id'], 'SUP-1' if m['bay'] == 1 else 'SUP', (m['axis'][0][0], y, m['axis'][0][2]), dict(purlin=m['id'], rafter='F%d:R' % m['bay']), 'purlin support', ['schedules/purlins'], m['id'] + ':support')
    add('C:ROOF', None, None, None, 'roof anchor', ['connections/anchor'], 'F1:R:end', scope='delegated', detail_ref=dict(id='ROOF-ANCHOR', revision='1'), representation='Roof anchors on the high eave', responsible_party='Anchor supplier')
    return out


def design_records():
    return [record('members', 'col', section=COLUMN, selection='two channels back to back', bracing_assumption='girts', limit_state='flexure', DC=0.71),
            record('members', 'raf', section=RAFTER, selection='one channel', bracing_assumption='purlins', limit_state='flexure', DC=0.82), record('members', 'spare', section=RAFTER, selection='member of another building', DC=0.1),
            record('connections', 'moment', components=dict(plate='1/4 in. bracket', bolts='8 x 1/2 in.'), selection='bracket K1', demand=412.5, M_u_kipin=412.5, capacity=600.0, limit_state='bolt bearing', DC=0.69),
            record('connections', 'anchor', components='roof anchor by others', demand=2.4, demand_type='shear', demand_unit='kip', capacity=4.0, limit_state='pull-out ± 10 %', DC=0.6),
            record('anchorage', 'base', selection='base plate on anchor rods', V_design_kip=3.1, T_design_kip=2.2, C_design_kip=14.0, limit_state='rod tension', DC=0.44),
            record('schedules', 'purlins', schedule='purlins', selection='zee purlins', limit_state='flexure', DC=0.93, rows=[dict(id='p-end', member='purlin in the end bay', section=HEAVY_ZEE, limit_state='flexure at the lap', DC=0.93), dict(id='g-1', member='girt', section=ZEE, limit_state='flexure', DC=0.5)]),
            record('drift_table', 'sway', check='frame_sway', criterion='H/100', value_in=1.1, limit_in=1.44, DC=0.76, ok=True),
            record('drift_table', 'theta', check='seismic_stability', criterion='theta below its limit', value=0.0413, limit=0.1, ok=True),
            record('flange_bracing', 'fb-1', flange='inside', member='rafter', P_brace_kip=0.4125, DC=0.33), record('delegated_design', 'dd-1', item='roof anchors', by='anchor supplier')]


def complete(package):
    """Adds what a package needs to be accepted for a delivery: revisions of the templates, joints, the use of every record and the source."""
    ph, records, count = package['physical'], package['design_records'], {}
    for r in records:
        r['source_pointer'] = '/%s/%d' % (r['table'], count.get(r['table'], 0)); count[r['table']] = count.get(r['table'], 0) + 1
    for t in ph['assemblies']:
        t['revision'] = fingerprint({k: v for k, v in t.items() if k != 'revision'})
    revision = {t['id']: t['revision'] for t in ph['assemblies']}; used = {c['joint_id'] for c in ph['connections']}
    for c in ph['connections']:
        if 'assembly_instance' in c:
            c['assembly_instance']['revision'] = revision[c['assembly_instance']['template_id']]
    for m in ph['members']:
        for i, end in enumerate(('start', 'end')):
            joint = '%s:%s' % (m['id'], end); ph['joints'].append(dict(id=joint, status='declared', level=m.get('level'), declaration_source='test', point=m['axis'][i], member_ends=[dict(member_id=m['id'], end=end)]))
            if joint not in used:
                ph['joint_dispositions'].append(dict(joint_id=joint, reason='joint of a fictional building'))
    axis = {m['id']: m['axis'] for m in ph['members']}
    for c in ph['connections']:                                # a purlin crosses its rafter away from its end
        if c['joint_id'].endswith(':support'):
            f = c['assembly_instance']; o = f['origin']; held = []
            for i in f['bindings'].values():
                a, b = axis[i]; k = 0 if i.endswith(':R') else 1; s = (o[k] - a[k]) / (b[k] - a[k]); held.append(dict(member_id=i, station=s, offset=[q - (u + s * (v - u)) for q, u, v in zip(o, a, b)]))
            ph['joints'].append(dict(id=c['joint_id'], status='declared', level=0, declaration_source='test', point=o, member_ends=[], attachments=held))
    linked = {r for k in ('members', 'connections') for e in ph[k] for r in e['design_record_ids']}
    ph['record_dispositions'] = [dict(record_id=r['id'], status='covered_by_assembly', reason='typical record of a fictional building', entity_ids=[ph['members'][0]['id']]) for r in records if r['id'] not in linked]
    package.update(schema_version='1.0', units=dict(length='in', force='kip', stress='ksi'), required=True, source_findings=[], layout_evidence={}, analysis=dict(nodes=[], elements=[]), readiness=dict(status='ready', findings=[], counts={}),
                   provenance=dict(module='CFS', mode='model_only_replay', producer_revision=None, analysis_executed=False, package_file='calc_package_cfs.json', engine_files={}, source_files={}))
    return package


def open_shed(change=None):
    """The package.  ``change(package)`` may alter it before joints and the use of the records are added."""
    members = steel(); half = dict(component=channel('800S200-97', 8.0, 2.0, 0.1017)); zee = dict(status='declared', family='z', lip_inside=False, lip_angle_deg=130.0)
    profiles = [half['component'], channel(RAFTER, 10.0, 2.5, 0.1017), channel(POST, 6.0, 2.0, 0.0713), plain(STRAP, 'flat', width=4.0, thickness=0.0566),
                dict(id=COLUMN, designation=COLUMN, family='built_up', status='declared', dimensions={}, components=[dict(profile_id='800S200-97', offset=[0.05085, 0.0], rotation_deg=0.0), dict(profile_id='800S200-97', offset=[-0.05085, 0.0], rotation_deg=180.0)])]
    profiles += [dict(zee, id=n, designation=n, dimensions=dict(d=8.0, b=2.5, t=t, r=2 * t, lip=0.773)) for n, t in ((ZEE, 0.0566), (HEAVY_ZEE, 0.1017))]
    materials = [dict(id=k, specification=v, status='declared') for k, v in dict(ST50='ASTM A1003 ST50H', A36='ASTM A36', F1554='ASTM F1554 Grade 36', C1513='ASTM C1513').items()]
    openings = [dict(id=n, kind='door', host_id=h, level=0, status='declared', declaration_source='test', design_record_ids=[], vertices=v) for n, h, v in (('O:END', 'EW:H', [[162.0, 0.0, 0.0], [318.0, 0.0, 0.0], [318.0, 0.0, 120.0], [162.0, 0.0, 120.0]]), ('O:SIDE', 'DW:H', [[0.0, 342.0, 0.0], [0.0, 378.0, 0.0], [0.0, 378.0, 84.0], [0.0, 342.0, 84.0]]))]
    package = dict(schema='steltic.bim_package', module='CFS', building_id='FICTIONAL_OPEN_SHED', reference_system=dict(basis='fictional', grids=[], levels=[dict(level=i, name=n, elevation_in=z) for i, (n, z) in enumerate((('Base', 0.0), ('Low eave', EAVE), ('High eave', HIGH)))]),
                   design_context=dict(code='none, fictional building', system='sbmf', wind=dict(condition='Doors stay closed in a storm.'),
                                       physical_design=dict(schema='steltic.cfs_physical_design', kind='portal', frame=dict(column=dict(n=2, section='800S200-97', record='members/col'), rafter=dict(n=1, section=RAFTER, record='members/raf')), purlins=dict(lap_ft=LAP / 12.0), doors=[dict(line=3, bay=3, width_ft=12.0, height_ft=10.0)])),
                   design_records=design_records(),
                   physical=dict(members=members, panels=[], openings=openings, profiles=profiles, materials=materials, connections=connections(members), assemblies=assemblies(), joints=[], joint_dispositions=[], analysis_only=[],
                                 interfaces=[dict(id='I:slab', scope='delegated', status='declared', declaration_source='test', detail_ref=dict(id='SLAB', revision='1'), representation='Concrete slab and footings', responsible_party='Foundation engineer')],
                                 coverage=dict(primary_members=dict(complete=True, basis='All frames are located.'), secondary_members=dict(complete=True, basis='Purlins, girts and bracing are located.'), openings=dict(complete=True, basis='The door of bay 3 is framed by its supplier.'), connections=dict(complete=True, basis='Bases and purlin supports are located.'))))
    package = copy.deepcopy(package)
    if change:
        change(package)
    return copy.deepcopy(complete(package))


def write_portal_job(folder, package):
    """A job folder as ``write_job`` writes it; the report also has a row for every item inside a schedule record."""
    folder = write_job(folder, package); rows = [q for r in package['design_records'] for q in r['data'].get('rows') or []]; report = folder / 'report.html'
    report.write_text(report.read_text(encoding='utf-8') + '<table>%s</table>' % ''.join('<tr>%s</tr>' % ''.join('<td>%s</td>' % ('%.2f' % v if isinstance(v, float) else v) for v in q.values()) for q in rows), encoding='utf-8')
    return folder
