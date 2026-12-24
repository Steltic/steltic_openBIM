"""Portal sheets and the common sheets of the native CFS drawing set, read back from the finished PDF.

The building is ``cfs_native_portal_samples.open_shed``: fictional, five frames with an interior column line.  Each test names
a fault that a drawing set of such a building had: a sheet left something out, printed a wrong count or an unexplained value.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest

pytest.importorskip('reportlab')
pytest.importorskip('pypdf')

from cfs_native_portal_samples import HEAVY_ZEE, ZEE, box, open_shed, roof, write_portal_job
from cfs_native_samples import record
from steltic_openbim import cfs_delivery, cfs_native_pdf

STATE = dict(revision=1, source_model_sha256='0' * 64, drawing_status='candidate')


class Drawing(object):
    """A drawing set: texts and content of every sheet, and the register of what was drawn."""

    def __init__(self, package, folder):
        from pypdf import PdfReader
        cfs_native_pdf.generate(package, STATE, folder); reader = PdfReader(str(Path(folder) / 'drawings.pdf')); self.package = package
        self.model = json.loads((Path(folder) / 'cfs_drawing_model.json').read_text(encoding='utf-8')); self.title = {s['number']: s['title'] for s in self.model['sheets']}
        self.text = {s['number']: ' '.join(reader.pages[s['page'] - 1].extract_text().split()) for s in self.model['sheets']}; self.content = {s['number']: reader.pages[s['page'] - 1].get_contents().get_data().decode('latin-1') for s in self.model['sheets']}

    def sheet(self, title):
        """Number of the only sheet whose title contains the words."""
        hits = [n for n, t in self.title.items() if title in t]; assert len(hits) == 1, '%s: sheets %s' % (title, hits)
        return hits[0]

    def on(self, title):
        return self.text[self.sheet(title)]


@pytest.fixture(scope='module')
def shed(tmp_path_factory):
    return Drawing(open_shed(), tmp_path_factory.mktemp('shed'))


def drawn(tmp_path, change):
    return Drawing(open_shed(change), tmp_path)


# ---- portal sheets ----

def test_an_end_wall_has_an_elevation_with_its_framing_and_opening(shed):
    text = shed.on('End wall elevation: frame line 1')
    assert '2 x end-wall post, 600S200-68' in text and '2 x end-wall girt' in text and '1 x door header' in text
    assert "13'-0\" x 10'-0\"" in text and "sill at 0'-0\", head at 10'-0\"" in text
    assert not [t for t in shed.title.values() if t.startswith('End wall') and 'line 5' in t]           # the other end is open


def test_the_base_plan_shows_the_bases_of_posts_and_jambs(shed):
    text = shed.on('Column base and bracing plan')
    assert '15 column bases on 5 frame lines and 3 column lines.' in text and '2 x end-wall post' in text and '2 x door jamb' in text


def test_a_side_wall_shows_its_door_framing_and_the_words_of_the_package(shed):
    text = shed.on('Side wall elevation: column line A')
    assert '2 x door jamb' in text and '1 x door head' in text and "3'-0\" x 7'-0\"" in text
    other = shed.on('Side wall elevation: column line C'); assert "Door in bay 3: 12'-0\" x 10'-0\"" in other and 'The door of bay 3 is framed by its supplier.' in other
    assert 'by the building supplier' not in ' '.join(shed.text.values())


def test_every_interior_column_line_has_an_elevation(shed):
    text = shed.on('Interior column line elevation: column line B'); assert '2 straps STRAP4X54 in 1 braced bay' in text


def test_purlins_are_counted_by_the_section_of_each_member(shed):
    text = shed.on('Roof framing plan')
    assert '%s, 5 lines, 12 members' % ZEE in text and '%s, 4 lines, 8 members' % HEAVY_ZEE in text
    assert '%s (heavy line): 8 members, purlin lines 1.2, 1.3, 1.4, 1.5, bays 1, 4' % HEAVY_ZEE in text


def test_a_girt_line_is_drawn_only_where_it_has_members(shed):
    number = shed.sheet('Side wall elevation: column line A'); bay = 240.0 * 72.0 / int(re.search(r'Scale 1:(\d+)', shed.text[number]).group(1)); runs = {}
    for a, y, b, v in re.findall(r'n (\S+) (\S+) m (\S+) (\S+) l S', shed.content[number]):
        if y == v:
            runs.setdefault(y, []).append(round((float(b) - float(a)) / bay, 2))
    assert [1.0, 2.0] in [sorted(v) for v in runs.values()]                                              # one bay before the door and two behind it


def test_laps_are_measured_on_the_members(shed, tmp_path):
    assert "Purlins are lapped over every interior frame and run 1'-6\" past it on each side (15 laps on this sheet)." in shed.on('Roof framing plan')
    assert 'Girts end at the frames and are not lapped' in shed.on('Side wall elevation: column line C')
    with pytest.raises(ValueError, match='states a lap of 2'):
        drawn(tmp_path, lambda p: p['design_context']['physical_design']['purlins'].update(lap_ft=2.0))


def test_frames_with_other_joints_are_another_frame_type(shed):
    assert [t['frames'] for t in shed.model['portal']['frame_types']] == [[1], [2, 4, 5], [3]]


def test_a_frame_elevation_lists_and_refers_to_its_joints(shed):
    text = shed.on('Portal frame elevation PF3: Frame 3'); base = next(d['reference'] for d in shed.model['details'] if d['family'] == 'column base')
    assert '%s: 3 x column base (sheet S-401b)' % base in text and text.count(base) == 4                 # the list and one reference at each base
    first = shed.on('Portal frame elevation PF1: Frame 1'); assert 'purlin support: 5 at frame 1 (sheet S-402b)' in first


def test_a_frame_elevation_prints_only_the_records_of_its_members(shed):
    text = shed.on('Portal frame elevation PF3: Frame 3'); assert 'members/col' in text and 'members/raf' in text and 'members/spare' not in text


def test_references_do_not_hide_the_frame_behind_a_white_field(shed):
    assert not [n for n, t in shed.title.items() if t.startswith('Portal frame') and re.search(r' 44 17 re', shed.content[n])]


# ---- notes, scope and drawing list ----

def test_the_notes_name_the_work_by_others_of_the_package(shed):
    assert 'Concrete slab and footings. By: Foundation engineer.' in shed.text['G-001'] and '1 connections are marked as delegated' in shed.text['G-001'] and 'roof anchors (anchor supplier)' in shed.text['G-001']


def test_the_scope_sheet_has_the_statements_of_the_package(shed):
    text = shed.on('Scope, coverage and work by others')
    assert 'All frames are located.' in text and 'Doors stay closed in a storm.' in text and '15 x 2x800S200-97: portal column' in text


def test_the_note_on_member_lengths_follows_the_package(shed, tmp_path):
    def cut(p):
        p['physical']['coverage']['primary_members']['basis'] = 'Columns are modelled to their cut length.'
    assert 'Member lengths are design worklines, not shop cut lengths.' in shed.text['G-001']
    package = open_shed(cut); package['physical']['joints'][0]['member_ends'][0]['joint_offset'] = [0.0, 0.0, 4.0]
    assert 'the design package states "Columns are modelled to their cut length."' in Drawing(package, tmp_path).text['G-001']


def test_the_drawing_list_has_whole_titles_and_every_sheet(tmp_path):
    def many_rows(p):
        p['physical']['connections'][-1]['family'] = 'roof anchor at the high eave with a long name that needs more room than one line'
        p['design_records'] += [record('members', 'extra-%03d' % i, section='600S162-54', selection='extra member %d' % i, DC=0.5) for i in range(160)]
    d = drawn(tmp_path, many_rows); listed = d.text['G-001'].replace(' ', '')
    assert [n for n, t in d.title.items() if (n + t).replace(' ', '') not in listed] == [] and any(n.startswith('S-301') and n != 'S-301' for n in d.title)


def test_a_long_drawing_list_goes_on_a_further_sheet():
    from steltic_openbim.cfs_native_scope import list_columns, list_sheets, ROOM
    from steltic_openbim.cfs_native_sheet import Sheets
    sh = Sheets.__new__(Sheets); plan = [('G-001', 'Cover')] + [('S-%d' % (200 + i), 'A sheet with a title') for i in range(400)]; more = list_sheets(sh, plan)
    assert [n for n, _t in more] == ['G-001b'] and len(list_columns(sh, plan[:1] + more + plan[1:], ROOM)) <= 6 and list_sheets(sh, plan[:60]) == []


# ---- schedules ----

def test_drift_and_stability_records_without_a_length_are_printed(shed):
    text = shed.on('Seismic drift and stability schedule'); assert 'seismic stability' in text and '0.0413' in text
    assert 'frame sway' in shed.on('Serviceability schedule')


def test_every_connection_demand_says_what_it_is(shed):
    rows = {c['record']: c['cells'] for c in shed.model['cells'] if c['schedule'] == 'connections'}
    assert 'Moment (kip-in.)' in rows['connections/moment'] and 'Shear (kip)' in rows['connections/anchor']


def test_a_connection_prints_components_and_selection_as_text(shed):
    text = shed.on('Frame connection schedule'); assert 'plate: 1/4 in. bracket; bolts: 8 x 1/2 in.' in text and 'bracket K1' in text and "{'" not in text


def test_the_materials_of_the_model_are_listed_without_a_materials_record(shed):
    text = shed.on('Materials'); assert 'ASTM F1554 Grade 36' in text and 'anchor rod' in text


def test_a_record_table_without_a_layout_of_its_own_is_printed(shed):
    text = shed.on('Flange bracing schedule'); assert 'P brace (kip)' in text and '0.4125' in text


def test_signs_of_the_sheet_font_are_kept(shed):
    assert 'pull-out ± 10 %' in shed.on('Frame connection schedule')


def test_row_lines_keep_clear_of_the_next_row(shed):
    number = shed.sheet('Purlin, girt, flange brace'); rules = sorted(float(y) for _x, y, _u, v in re.findall(r'n (\S+) (\S+) m (\S+) (\S+) l S', shed.content[number]) if y == v)
    text = [float(y) for y in re.findall(r'1 0 0 1 \S+ (\S+) Tm', shed.content[number])]; rule = [y for y in rules if any(0 < y - t < 40 for t in text)]
    assert rule and all(y - max(t for t in text if t < y) > 0.72 * 11 + 3 for y in rule)


# ---- details ----

def test_every_design_of_a_connection_has_a_sheet_and_a_row(shed):
    text = shed.on('Connection design schedule'); assert 'frames 1, 2, 4, 5' in text and '4 x anchor rod: 0.75 in. dia. x 15 in., F1554' in text
    assert '4 x anchor rod' in shed.on('column base, design 2 of 2') and '2 x anchor rod' in shed.on('column base, design 1 of 2')
    located = {c['id'] for c in shed.package['physical']['connections'] if c.get('assembly_instance')}; ids = [i for d in shed.model['designs'] for i in d['ids']]
    assert sorted(ids) == sorted(located)


def test_the_ratio_of_a_schedule_names_its_item(shed):
    assert 'governing value of schedule purlins, item p-end, purlin in the end bay: flexure.' in shed.on('purlin support, design 1 of 2')


def test_parts_have_the_screw_size_of_the_package_and_a_material(shed):
    text = shed.on('purlin support, design 1 of 2')
    assert '4 x purlin to cleat: No. 12 (modelled 0.216 in. dia. x 0.8 in.), C1513' in text and 'C1513 = ASTM C1513' in text and 'not an order length' in text


def test_a_detail_shows_members_that_touch_it_without_being_named(shed):
    assert re.search(r'Other members within 1 in\. of the parts, not named by the joint: .*roof bracing strap|Members of this joint in the picture: .*roof purlin.*portal rafter|Members of this joint in the picture: .*portal rafter.*roof purlin', shed.on('purlin support, design 1 of 2'))


def test_a_turned_box_has_its_true_outline(shed):
    number = shed.sheet('purlin support, design 1 of 2'); slopes = [abs((float(d) - float(b)) / (float(c) - float(a))) for a, b, c, d in re.findall(r'n (\S+) (\S+) m (\S+) (\S+) l S', shed.content[number]) if abs(float(c) - float(a)) > 20]
    assert sum(abs(s - 1.0) < 0.01 for s in slopes) >= 2


def test_a_plate_with_a_free_outline_is_drawn(tmp_path):
    def gusset(p):
        a, b = [[0.0, -5.0, 0.0], [6.0, -5.0, 0.0], [0.0, -5.0, 9.0]], [[0.0, -4.5, 0.0], [6.0, -4.5, 0.0], [0.0, -4.5, 9.0]]
        faces = [a, b[::-1]] + [[a[j], a[i], b[i], b[j]] for i, j in ((0, 1), (1, 2), (2, 0))]
        for t in p['physical']['assemblies'][:2]:
            t['parts'].append(dict(id='gusset', kind='cleat_plate', material_id='A36', parameters=dict(role='gusset', thickness_in=0.5), geometry=dict(type='mesh', faces=faces)))
    assert '1 x gusset: 0.5 in. thick, outline as drawn, A36' in drawn(tmp_path, gusset).on('column base, design 1 of 2')


def test_the_overall_length_does_not_run_to_the_tips_of_screws(tmp_path):
    def long_screw(p):
        for t in p['physical']['assemblies'][2:]:
            t['parts'] = [box('cleat', 'cleat_plate', (-3.0, -0.125, -9.0), (6.0, 0.25, 12.0), 'support cleat')] + [q for q in t['parts'] if q['kind'] == 'screw']; t['parts'][1]['geometry'].update(axis=[-1.0, 0.0, 0.0], length=5.0)
    text = drawn(tmp_path, long_screw).on('purlin support, design 1 of 2'); assert '6.00 in. overall' in text


def test_a_delegated_interface_names_the_sheets_with_its_demands(shed):
    assert 'demands are on sheet %s.' % shed.sheet('Frame connection schedule') in shed.on('roof anchor')


def test_a_delegated_interface_names_every_table_with_its_item(tmp_path):
    d = drawn(tmp_path, lambda p: p['design_records'].append(record('anchor_forces', 'anchor', uplift_kip=2.4)))
    want = {d.sheet('Frame connection schedule'), d.sheet('Anchor forces schedule')}; assert set(re.findall(r'S-3\d\d', d.on('roof anchor'))) == want


def test_a_mark_stands_in_a_view_that_shows_its_member():
    from types import SimpleNamespace
    from steltic_openbim.cfs_native_details import Frame, draw_marks
    spots = []; views = [('elevation', lambda x, y: (200 + x, 200 + y), (0, 0, 400, 400)), ('plan', lambda x, y: (1200 + x, 200 + y), (1000, 0, 400, 400)), ('section', lambda x, y: (2200 + x, 200 + y), (2000, 0, 400, 400))]
    sheet = SimpleNamespace(views=views, label=lambda at, t, *a, **k: spots.append((t, at[0]))); deep = dict(id='D', family='rhs', designation='D', dimensions=dict(b=40.0, h=900.0, t=1.0))
    member = dict(id='M:1', kind='beam', role='deep beam', profile_id='D', material_id='ST50', axis=[[-500.0, 0.0, 0.0], [500.0, 0.0, 0.0]], local_y=[0.0, 1.0, 0.0]); model = dict(marks=[dict(mark='BM1', kind='beam', role='deep beam', section='D', material='ST50')])
    draw_marks(sheet, model, [member], Frame(dict(origin=[0.0, 0.0, 0.0], x_axis=[1.0, 0.0, 0.0], y_axis=[0.0, 1.0, 0.0])), {'D': deep})
    assert [t for t, _at in spots] == ['BM1'] and 1000 <= spots[0][1][0] <= 1400                         # top and bottom lie outside the elevation, the sides show in the plan


def test_a_label_covers_lines_sooner_than_a_text():
    from steltic_openbim.cfs_native_sheet import Sheets
    sh = Sheets.__new__(Sheets); sh.boxes = [(0.0, 0.0, 20.0, 10.0)]; sh.segments = [((0.0, y), (100.0, y)) for y in (31.0, 33.0, 35.0)]
    assert sh.crowd((0.0, 30.0, 20.0, 40.0)) < sh.crowd((0.0, 0.0, 20.0, 10.0))


# ---- one name, one meaning ----

def test_a_member_mark_never_equals_a_name_of_a_design_record(shed, tmp_path):
    def named(p):
        p['design_records'] += [record('members', 'P2', section='600S162-54', selection='a member with the name of a mark', DC=0.5), record('odd', 'o-1', item='rf1')]
    before = {(m['kind'], m['role'], m['section']): m['mark'] for m in shed.model['marks']}; d = drawn(tmp_path, named); after = {(m['kind'], m['role'], m['section']): m['mark'] for m in d.model['marks']}
    assert {k: v for k, v in after.items() if v != before[k]} == {k: 'M' + v for k, v in before.items() if k[0] in ('purlin', 'rafter')} and before['purlin', 'roof purlin', HEAVY_ZEE] in ('P1', 'P2')      # the whole family of a prefix
    table = d.text['S-501']; assert 'MP1 roof purlin' in table and 'MP2 roof purlin' in table and 'MRF1 portal rafter' in table and not re.search(r'(?<!\w)(P1|P2|RF1) ', table)
    details = ' '.join(d.text[n] for n in d.title if n.startswith('S-4')); assert re.search(r'MP[12]: 1 x roof purlin', details) and not re.search(r'(?<![\w:])(P[12]|RF1)(?![\w:])', details)
    assert 'P2' in d.on('Portal frame member schedule') and set(d.model['names']) == {'member_marks', 'design_records'}         # the record keeps its name


def test_marks_stay_as_they_are_without_a_collision(shed):
    assert {m['mark'] for m in shed.model['marks'] if m['kind'] in ('purlin', 'rafter', 'column')} == {'P1', 'P2', 'RF1', 'C1'}


# ---- nothing is left out ----

def test_a_roof_overhang_stays_clear_of_the_text_and_has_its_dimension(tmp_path):
    """The rafter ran into the text column, and no sheet gave the length of the overhang."""
    from steltic_openbim.cfs_native_sheet import H, MARGIN, TITLE_H, W

    def overhang(p):
        for m in p['physical']['members']:
            if m['kind'] == 'rafter':
                m['axis'] = [[-72.0, m['axis'][0][1], roof(-72.0)], [552.0, m['axis'][1][1], roof(552.0)]]
    d = drawn(tmp_path, overhang); frame, plan = d.sheet('Portal frame elevation PF3: Frame 3'), d.sheet('Roof framing plan')
    for n in (frame, plan):
        assert [q['label'] for q in d.model['dimensions'] if q['sheet'] == n and q['kind'] == 'roof_overhang'] == ["6'-0\""] * 2 and "6'-0\"" in d.text[n]
    points = [(float(x), float(y)) for x, y in re.findall(r'(?<![\d.])(-?[\d.]+) (-?[\d.]+) [ml]\b', d.content[frame])]
    assert points and not [q for q in points if W - MARGIN - 700 < q[0] < W - MARGIN - 5 and MARGIN + TITLE_H + 5 < q[1] < H - MARGIN - 5]


def printed(d, number):
    """[(text, box)] of the texts of a sheet; a turned text has a box that is higher than wide."""
    from reportlab.pdfbase.pdfmetrics import stringWidth
    out = []; n = r'(-?[\d.]+)'
    for block in re.split(r'^(?=q$)|^Q$', d.content[number], flags=re.M):
        turned = re.search(r'^0 1 -1 0 %s %s cm$' % (n, n), block, flags=re.M)
        for size, x, y, text in re.findall(r'/F\d+ %s Tf [\d.]+ TL ET\nBT 1 0 0 1 %s %s Tm \(((?:[^()\\]|\\.)*)\) Tj' % (n, n, n), block):
            x, y, high, text = float(x), float(y), 0.7 * float(size), text.replace('\\', ''); w = stringWidth(text, 'Helvetica', float(size))
            if turned:
                at, foot = float(turned.group(1)) - y, float(turned.group(2)) + x; out.append((text, (at - high, foot, at, foot + w)))
            else:
                out.append((text, (x, y, x + w, y + high)))
    return out


def test_levels_close_together_have_readable_names_and_heights(tmp_path):
    """The names of two of three close levels, and the two heights between them, stood on top of each other."""
    def close(p):
        levels = p['reference_system']['levels']; eave = levels[-1]['elevation_in']
        levels[1:] = [dict(level=i, name=n, elevation_in=z) for i, (n, z) in enumerate((('Low eave', eave - 17.375), ('High eave', eave - 3.0), ('Roof edge', eave)), 1)]
    d = drawn(tmp_path, close); names = ('Base ', 'Low eave ', 'High eave ', 'Roof edge ')
    for title in ('Portal frame elevation PF3: Frame 3', 'End wall elevation: frame line 1'):
        found = [q for q in printed(d, d.sheet(title)) if q[0].startswith(names) or q[0] in ("1'-2 3/8\"", "0'-3\"")]
        assert len([q for q in found if q[0].startswith(names)]) == 4 and {"1'-2 3/8\"", "0'-3\""} <= {q[0] for q in found}
        for i, (one, a) in enumerate(found):
            for two, b in found[i + 1:]:
                assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1], '%s: "%s" stands on "%s"' % (title, one, two)


def test_the_base_plan_refers_to_the_note_on_work_by_others(shed):
    number = re.search(r'Foundations: see general note (\d+)', shed.on('Column base and bracing plan')).group(1)
    assert '%s. Work by others' % number in shed.on('General notes')


def test_an_existing_connection_has_no_ratio_and_no_demands_on_its_sheet(tmp_path):
    def existing(p):
        next(r for r in p['design_records'] if r['id'] == 'connections/anchor')['data'].update(limit_state='n/a', DC=0.0, demand=None)
    text = drawn(tmp_path, existing).on('roof anchor')
    assert 'Demand / capacity: existing (not in scope)' in text and 'Existing connection, not in the scope of this design' in text and 'demands are' not in text


def test_a_member_on_no_sheet_stops_the_drawing_set(tmp_path):
    def lost(p):
        p['physical']['members'].append(dict(p['physical']['members'][-1], id='X:1', kind='post', role='lonely post', axis=[[200.0, 500.0, 0.0], [200.0, 500.0, 90.0]]))
    with pytest.raises(ValueError, match='1 members are on no plan or elevation: 1 x lonely post; first: X:1'):
        drawn(tmp_path, lost)


def test_an_opening_on_no_sheet_stops_the_drawing_set(tmp_path):
    with pytest.raises(ValueError, match='Openings on no elevation: O:LOST'):
        drawn(tmp_path, lambda p: p['physical']['openings'].append(dict(p['physical']['openings'][0], id='O:LOST', vertices=[[200.0, 500.0, 0.0], [230.0, 500.0, 0.0], [230.0, 500.0, 80.0]])))


def test_a_record_on_no_sheet_stops_the_drawing_set(tmp_path):
    with pytest.raises(ValueError, match=r'Design records that no sheet prints: odd \(1\): odd/o-1'):
        drawn(tmp_path, lambda p: p['design_records'].append(record('odd', 'o-1', nested=dict(a=[1, 2], b=dict(c=3)))))


def test_two_runs_give_the_same_file(tmp_path):
    code = "import json, sys; from steltic_openbim import cfs_native_pdf as c; print(c.generate(json.load(open(sys.argv[1], encoding='utf-8')), json.loads(sys.argv[2]), sys.argv[3])['pdf_sha256'])"
    (tmp_path / 'p.json').write_text(json.dumps(open_shed()), encoding='utf-8'); path = str(Path(cfs_native_pdf.__file__).parents[1])
    got = {subprocess.run([sys.executable, '-c', code, str(tmp_path / 'p.json'), json.dumps(STATE), str(tmp_path / s)], env=dict(os.environ, PYTHONHASHSEED=s, PYTHONPATH=path), capture_output=True, text=True, check=True).stdout.strip() for s in ('1', '2', '3')}
    assert len(got) == 1


def test_the_fictional_building_passes_the_delivery_certificate(tmp_path):
    result = cfs_delivery.deliver(write_portal_job(tmp_path / 'job', open_shed()), tmp_path / 'delivery'); assert [c['name'] for c in result['checks'] if not c['passed']] == []
