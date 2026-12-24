"""Wall sheets and wall schedules of the native CFS drawing set, read back from the finished PDF.

The building is ``cfs_native_samples.split_level_building``: fictional, two storeys on a slope.  Each test names a fault that
the drawing set of such a building had: a sheet left something out, showed it at the wrong place or printed a rounded or
unexplained value.
"""
from collections import Counter, defaultdict
import json
import re

import pytest

pytest.importorskip('reportlab')
pytest.importorskip('pypdf')

from cfs_native_samples import JOIST, split_level_building, write_job
from steltic_openbim import cfs_native_pdf

INK, LIGHT, GREEN = '#1d2b33', '#c9d1d3', '#1f7a4d'


class Page(object):
    """Texts (text, x, y, width, size, turned) and straight lines (start, end, colour) of one sheet, in points."""

    def __init__(self, page, reader):
        from pypdf.generic import ContentStream
        from reportlab.pdfbase.pdfmetrics import stringWidth
        fonts = {k: str(v.get_object()['/BaseFont'])[1:] for k, v in page['/Resources']['/Font'].items()}
        self.texts, self.lines = [], []
        matrix, color, font, at, stack, path, last = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0], None, None, None, [], [], None

        def times(m, n):
            return [m[0] * n[0] + m[1] * n[2], m[0] * n[1] + m[1] * n[3], m[2] * n[0] + m[3] * n[2], m[2] * n[1] + m[3] * n[3], m[4] * n[0] + m[5] * n[2] + n[4], m[4] * n[1] + m[5] * n[3] + n[5]]
        for args, op in ContentStream(page.get_contents(), reader).operations:
            op = op.decode(); v = [float(a) for a in args] if op in ('cm', 'RG', 'Tm', 'm', 'l') else None
            if op == 'q':
                stack.append((matrix, color))
            elif op == 'Q':
                matrix, color = stack.pop()
            elif op == 'cm':
                matrix = times(v, matrix)
            elif op == 'RG':
                color = '#' + ''.join('%02x' % round(a * 255) for a in v)
            elif op == 'Tf':
                font = (fonts[args[0]], float(args[1]))
            elif op == 'Tm':
                at = v
            elif op == 'Tj':
                m = times(at, matrix); text = args[0] if isinstance(args[0], str) else args[0].decode('latin-1')
                self.texts.append((text, m[4], m[5], stringWidth(text, *font), font[1], abs(m[1]) > 0.5))
            elif op in ('m', 'l'):
                p = tuple(times([1.0, 0.0, 0.0, 1.0] + v, matrix)[4:])
                if op == 'l':
                    path.append((last, p))
                last = p
            elif op in ('S', 's', 'B', 'b', 'n', 'f', 'f*', 'B*'):
                self.lines += [(a, b, color) for a, b in path if op in ('S', 's', 'B', 'b')]; path = []
        self.words = ' '.join(t[0] for t in self.texts)

    def find(self, pattern, turned=None):
        return [t for t in self.texts if re.search(pattern, t[0]) and turned in (None, t[5])]

    def one(self, pattern):
        hits = self.find(pattern); assert hits, 'no text %r on this sheet' % pattern
        return hits[0]

    def says(self, text):
        """The text stands on the sheet, in one line or over several lines of a paragraph."""
        return re.sub(r'\s+', '', text) in re.sub(r'\s+', '', self.words)

    def level(self, name):
        """Height on paper of a level line."""
        return self.one('^%s  ' % re.escape(name))[2] - 5

    def boxes(self):
        return [(t, (x - 0.72 * h, y, x + 0.2 * h, y + w) if turned else (x, y - 0.2 * h, x + w, y + 0.72 * h)) for t, x, y, w, h, turned in self.texts if t.strip()]


class Set(object):
    """A drawing set made from a package: its sheets by number and its register."""

    def __init__(self, package, dest):
        from pypdf import PdfReader
        cfs_native_pdf.generate(package, dict(revision=1, source_model_sha256='0' * 64, drawing_status='source_geometry'), dest)
        self.package = package; self.model = json.loads((dest / 'cfs_drawing_model.json').read_text(encoding='utf-8')); reader = PdfReader(str(dest / 'drawings.pdf'))
        self.sheets = {s['number']: Page(reader.pages[s['page'] - 1], reader) for s in self.model['sheets']}; self.titles = {s['number']: s['title'] for s in self.model['sheets']}

    def elevation(self, label):
        return self.sheets[next(n for n, t in self.titles.items() if t == 'Wall elevation: line ' + label)]

    def schedule(self, title):
        """The rows printed under a title, continuation sheets included."""
        numbers = [n for n, t in self.titles.items() if t.startswith(title)]; assert numbers, 'no schedule %r' % title
        return [c['cells'] for c in self.model['cells'] if c['sheet'] in numbers]

    def row(self, title, *cells):
        """The one row of a schedule that holds these cells."""
        rows = [r for r in self.schedule(title) if all(c in r for c in cells)]; assert len(rows) == 1, (title, cells, rows)
        return rows[0]


@pytest.fixture(scope='module')
def drawings(tmp_path_factory):
    return Set(split_level_building(), tmp_path_factory.mktemp('wall_sheets'))


# ---- stepped base ----

def test_foundation_plan_shows_the_walls_that_start_on_the_upper_base(drawings):
    page = drawings.sheets['S-100']
    for label in ('N', 'W/N', 'E/N'):
        assert page.find("^%s: base 9'-6\"$" % re.escape(label)), label
    assert not page.find('^(S|M|W/S|E/S): base')


def test_foundation_plan_shows_the_braced_bays_of_the_upper_base(drawings):
    page = drawings.sheets['S-100']; axis = page.one('^N$')[2]
    assert len([t for t in page.find('^SB') if abs(t[2] - axis) < 25]) == 2


def test_framing_plan_names_the_walls_with_no_storey_below(drawings):
    page = drawings.sheets['S-102']; assert page.says('no wall below them') and page.says("E/N, N, W/N: from storey 2, lowest bottom track at 9'-6\" (Entrance level)")


def test_set_out_of_a_wall_stands_at_its_own_base(drawings):
    page = drawings.elevation('N'); lengths = page.find("^30'-0\"$", turned=False)
    assert lengths and all(page.level('Garden slab') < t[2] < page.level('Entrance level') for t in lengths)
    assert page.says("This wall line starts at storey 2: lowest bottom track at 9'-6\" (Entrance level)")
    page = drawings.elevation('S'); assert all(t[2] < page.level('Garden slab') for t in page.find("^30'-0\"$", turned=False)) and not page.says('This wall line starts at')


# ---- elevations ----

def test_every_storey_has_the_set_out_of_its_segments(drawings):
    page = drawings.elevation('S'); assert len(page.find("^10'-0\"$", turned=False)) == 2                  # bays of 10 ft in storey 1, of 8 ft in storey 2
    upper = page.find("^8'-0\"$", turned=False); assert len(upper) == 2 and all(page.level('Entrance level') < t[2] < page.level('Roof bearing') for t in upper)


def test_heading_gives_track_rods_and_chords_of_every_storey(drawings):
    page = drawings.elevation('S')
    for text in ('Track, storey 1: 600T200-97', 'Track, storey 2: 600T150-54', 'Tie-down rods (dashed), storey 1: 1 in. dia.', 'Tie-down rods (dashed), storey 2: 5/8 in. dia.', 'Chord pack each segment end, storey 1: 4 x 600S250-97',
                 'Chord pack each segment end, storey 2: 2 x 600S200-68'):
        assert page.says(text), text
    assert drawings.elevation('N').says('Track: 600T150-54')


@pytest.mark.parametrize('half, other', [('W/S', 'W/N'), ('W/N', 'W/S'), ('E/S', 'E/N'), ('E/N', 'E/S')])
def test_member_over_two_wall_lines_is_cut_and_drawn_on_both_elevations(drawings, half, other):
    page = drawings.elevation(half); y = page.level('Roof bearing'); track = [q for q in page.lines if q[2] == INK and abs(q[0][1] - y) < 0.5 and abs(q[1][1] - y) < 0.5]
    left, right = min(p[0] for q in track for p in q[:2]), max(p[0] for q in track for p in q[:2])
    sloped = [q for q in page.lines if abs(q[1][0] - q[0][0]) > 0.9 * (right - left) and 5 < abs(q[1][1] - q[0][1]) and min(q[0][1], q[1][1]) > y - 5]
    assert sloped, 'the sloping top track is missing'
    assert all(left - 4 < p[0] < right + 4 for q in sloped for p in q[:2]), 'the sloping top track runs past the end of the wall'
    assert page.says('drag strap on the top track') and page.says('line ' + other)


def test_member_recorded_for_the_neighbour_is_drawn_where_it_lies(drawings):
    assert drawings.elevation('W/N').says('floor member at the wall') and not drawings.elevation('W/S').says('floor member at the wall')


def test_a_wall_with_one_full_length_segment_is_dimensioned_once(tmp_path):
    def full(package):
        line = package['design_context']['physical_design']['wall_lines']['X:M']
        for k, st in line['stories'].items():
            st['segments_ft'] = [[0.0, 30.0]]
        members = package['physical']['members']; members[:] = [m for m in members if not (m.get('wall_line') == 'X:M' and m['kind'] == 'strap' and m['segment'] == 2)]
    page = Set(split_level_building(full), tmp_path).elevation('M'); assert len(page.find("^30'-0\"$", turned=False)) == 1


def test_the_text_of_a_short_dimension_is_clear_of_its_own_ticks(tmp_path):
    def long(package):
        line = package['design_context']['physical_design']['wall_lines']['X:M']; line['end_ft'] = 300.0
        for st in line['stories'].values():
            st['segments_ft'] = [[2.0, 12.0], [18.0, 298.0]]
    page = Set(split_level_building(long), tmp_path).elevation('M'); boxes = [b for t, b in page.boxes() if t == "2'-0\""]; assert len(boxes) == 2
    ticks = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b, color in page.lines if color == INK and abs(abs(a[0] - b[0]) - 6) < 0.1 and abs(abs(a[1] - b[1]) - 6) < 0.1]; assert ticks
    assert not [(b, t) for b in boxes for t in ticks if b[0] - 3 < t[0] < b[2] + 3 and b[1] - 3 < t[1] < b[3] + 3]


def test_a_track_half_its_thickness_above_a_level_stands_on_the_level(tmp_path):
    def lift(package):
        for m in package['physical']['members']:
            if m['kind'] == 'bottom_track' and m['wall_line'] == 'X:N':
                m['axis'] = [[p[0], p[1], p[2] + 0.0508] for p in m['axis']]
    drawings = Set(split_level_building(lift), tmp_path); assert drawings.sheets['S-100'].find("^N: base 9'-6\"$") and drawings.elevation('N').says("lowest bottom track at 9'-6\" (Entrance level)")


# ---- plans ----

def test_sheet_titles_carry_the_names_of_the_levels(drawings):
    assert drawings.titles['S-101'].startswith('Entrance level') and not any(t.startswith('Level 2 ') for t in drawings.titles.values())


def test_every_joist_zone_can_be_located(drawings):
    page = drawings.sheets['S-101']; assert page.find('^1000S200-68 at 16 in. o.c.$') and page.find("^1000S250-97 at 16 in. o.c., x = 10'-0\" to 17'-0\"$")


def test_two_framed_areas_of_one_level_have_their_own_plans(drawings):
    plans = [n for n, t in drawings.titles.items() if 'framing plan' in t]; joists = lambda n: sum(q[2] == LIGHT and abs(q[0][0] - q[1][0]) < 0.01 and abs(q[0][1] - q[1][1]) > 100 for q in drawings.sheets[n].lines)
    assert sorted(joists(n) for n in plans) == [7, 21, 28]


def test_members_without_a_wall_line_are_on_the_plan_of_their_level(drawings):
    page = drawings.sheets['S-102']; assert page.says('14 x roof truss end vertical') and page.says('4 x block between truss bottom chords')


def test_a_member_that_fits_no_sheet_stops_the_set(tmp_path):
    def lose(package):
        del next(m for m in package['physical']['members'] if m['id'] == 'BL2')['level']
    with pytest.raises(ValueError, match='BL2'):
        Set(split_level_building(lose), tmp_path)


def test_a_joist_of_an_unknown_zone_stops_the_set(tmp_path):
    def lose(package):
        next(m for m in package['physical']['members'] if m['id'] == 'J1:03')['zone'] = 'Z9'
    with pytest.raises(ValueError, match='J1:03'):
        Set(split_level_building(lose), tmp_path)


def test_a_panel_outside_walls_and_decks_is_marked_and_listed(drawings):
    assert drawings.sheets['S-102'].find('^PN1$'); row = drawings.row('Schedule of panels outside', 'PN1')
    for text in ('horizontal strip under the trusses', "2'-0\" to 12'-6\"", '15/32 in.', 'No. 8 at 6 in.', 'S-102'):
        assert text in row, text


def test_the_slope_of_the_roof_is_on_the_roof_plan(drawings):
    assert drawings.sheets['S-102'].says('slope 1.50 in 12')


def test_the_axes_of_the_model_are_named_beside_the_wall_lines(drawings):
    page = drawings.sheets['S-100']; assert page.says('1 = wall line S') and page.says('A = wall line W')


# ---- sections ----

def test_building_sections_show_levels_wall_bases_and_slope(drawings):
    pages = [drawings.sheets[n] for n, t in drawings.titles.items() if t.startswith('Building section')]; assert len(pages) == 2
    assert all(p.says("Entrance level 9'-6\"") for p in pages) and any(p.says('1.50 in 12') for p in pages)
    assert any(p.says("Wall line N: lowest bottom track at 9'-6\"") and p.says("Wall line S: lowest bottom track at 0'-0\"") for p in pages)


def test_building_sections_name_joists_by_their_section(drawings):
    pages = [drawings.sheets[n] for n, t in drawings.titles.items() if t.startswith('Building section')]; words = [t[0] for p in pages for t in p.texts]
    assert JOIST in words and not [t for t in words if re.match(r'[A-Z]+\d+(:|$)', t)]            # a bare mark can be the name of another design record


# ---- schedules ----

def test_declared_widths_and_spacings_are_not_rounded(drawings):
    assert any('4.5 in. x' in c for r in drawings.schedule('Strap-braced bay types') for c in r) and any('2.5 in. o.c. edges' in c for r in drawings.schedule('Shear wall types') for c in r)
    page = drawings.sheets['S-101']; assert page.says('4.5 in. x') and page.says('at 2.5 in. edges')


def test_the_thickness_of_a_panel_is_printed_once(drawings):
    for text in [' '.join(r) for r in drawings.schedule('Shear wall types')] + [drawings.sheets['S-101'].words, drawings.sheets['S-102'].words]:
        assert 'rated wood panel' in text and not re.search(r'(\d+/\d+ in\.)( rated wood panel)?,? *\(?\1', text)


def test_the_legend_tells_the_wall_types_apart(drawings):
    page = drawings.sheets['S-102']; said = defaultdict(list)
    for text, *_rest in page.find(r'^S[WB]\d: '):
        said[text.split(': ', 1)[1]].append(text[:3])
    assert sum(len(v) for v in said.values()) == 4 and all(len(v) == 1 for v in said.values()), dict(said)


def test_every_segment_length_is_scheduled(drawings):
    assert "1 x 6'-0\", 1 x 4'-6\"" in drawings.row('Shear wall schedule', 'W/S', '1')


def test_the_ratio_stands_beside_the_check_that_governs(drawings):
    row = drawings.row('Shear wall schedule', 'S', '1'); assert row[-2:] == ['storey drift ratio: 0.0205 of 0.0250', '0.82']
    row = drawings.row('Diaphragm schedule', 'dia-1'); assert row[-2:] == ['edge screws into the blocking: 433.7 of 499.0 lb/ft', '0.87']
    row = drawings.row('Floor and roof framing', 'truss-1'); assert row[-2:] == ['chord force and moment', '0.70']


def test_tie_downs_and_chords_have_a_row_for_every_line_and_storey(drawings):
    rows = drawings.schedule('Tie-down rod and chord'); assert Counter((r[0], r[1]) for r in rows) == Counter([(n, k) for n in ('S', 'M', 'W/S', 'E/S') for k in '12'] + [(n, '2') for n in ('N', 'W/N', 'E/N')])
    low, high = (next(r for r in rows if r[:2] == ['S', k]) for k in '12'); assert '31.4' in low and '4 x 600S250-97' in low and '12.7' in high and '2 x 600S200-68' in high
    assert '0.79' in low and '31.4' not in high and '0.79' not in high                                    # the ratio belongs to the tension of storey 1


def test_anchorage_has_a_row_for_every_line_and_the_rule_of_the_package(drawings):
    rows = drawings.schedule('Base anchorage'); assert sorted((r[0], r[1]) for r in rows) == [('E/N', '2'), ('E/S', '1'), ('M', '1'), ('N', '2'), ('S', '1'), ('W/N', '2'), ('W/S', '1')]
    assert any('7 in each 10 ft bay, elsewhere at 48 in. o.c.' in c for r in rows if r[0] == 'S' for c in r) and not any('17 in. o.c.' in c for r in rows for c in r)


@pytest.mark.parametrize('title, item, place', [('Stud and chord', 'chord-X-S-s1', 'line S, storey 1, each segment end'), ('Stud and chord', 'chord-X-N-s2', 'line N, storey 2'), ('Diaphragm', 'dia-1', 'floor at the entrance level'), ('Floor and roof framing', 'joist-1', 'south half, entrance level'),
                                                ('Collector', 'W/S', 'roof bearing level')])
def test_schedules_name_the_place_of_each_item(drawings, title, item, place):
    assert place in drawings.row(title, item)


# ---- legibility and completeness ----

def test_marks_of_walls_are_clear_of_the_other_members_of_a_plan(tmp_path):
    def cross(package):
        members = package['physical']['members']; block = next(m for m in members if m['id'] == 'BL1')
        for i, y in enumerate((12.0 * 4 - 1, 12.0 * 12.75)):                           # lines of blocks through the middle of the wall segments of line W
            members.append(dict(block, id='BX%d' % i, axis=[[2.0, y, 230.0], [120.0, y, 230.0]]))
    page = Set(split_level_building(cross), tmp_path).sheets['S-102']; green = [q for q in page.lines if q[2] == GREEN]; assert green
    for t, b in page.boxes():
        if t == 'SW2':
            assert not [q for q in green if min(q[0][0], q[1][0]) < b[2] and max(q[0][0], q[1][0]) > b[0] and b[1] < q[0][1] < b[3]], b


def test_no_text_covers_another_on_plans_elevations_and_sections(drawings):
    bad = defaultdict(list)
    for number, page in drawings.sheets.items():
        boxes = page.boxes() if number.startswith(('S-1', 'S-2')) else []
        for i, (t, a) in enumerate(boxes):
            bad[number] += [(t, u) for u, b in boxes[i + 1:] if min(a[2], b[2]) - max(a[0], b[0]) > 1 and min(a[3], b[3]) - max(a[1], b[1]) > 1]
    assert not any(bad.values()), {k: v[:6] for k, v in bad.items() if v}


def test_a_split_level_building_is_delivered_with_a_full_certificate(tmp_path):
    pytest.importorskip('ifcopenshell')
    from steltic_openbim import cfs_delivery
    result = cfs_delivery.deliver(write_job(tmp_path / 'job', split_level_building()), tmp_path / 'delivery')
    assert result['passed'] is True and len(result['checks']) == 10 and all(c['checked'] > 0 for c in result['checks'])
