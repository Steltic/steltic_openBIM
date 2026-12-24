"""Grid axes and stiffener lips of the exported IFC: two-dimensional axes on the placement of their grid, closed solids that face outwards."""
import json
import math
from pathlib import Path

import ifcopenshell
import ifcopenshell.validate
import pytest

from steltic_openbim import cfs_delivery_verification as check
from steltic_openbim.drawing_workflow import initial_state, write_json
from steltic_openbim.ifc_export import export_drawing
from steltic_openbim.ifc_handoff import grids
from steltic_openbim.pilots.geometry import extrude, strips

INCH = 0.0254


def folder(tmp_path, height=0.0):
    p = json.loads((Path(__file__).parent / 'fixtures/synthetic_bim_package.json').read_bytes())
    s = math.sqrt(0.5) * 120.0
    p['reference_system'] = dict(basis='Test grid', grids=[
        dict(id='A', label='A', direction='U', points_in=[[0.0, 0.0, height], [s, s, height]]), dict(id='B', label='B', direction='U', points_in=[[120.0, 0.0, height], [120.0 + s, s, height]]),
        dict(id='1', label='1', direction='V', points_in=[[0.0, 0.0, height], [120.0, 0.0, height]])], levels=[dict(level=0, name='Base', elevation_in=0.0), dict(level=1, name='Roof', elevation_in=144.0)])
    p.update(module='CFS', require_connection_parts=True)
    write_json(tmp_path / 'source.json', p); write_json(tmp_path / 'state.json', initial_state(p, 1))
    return p


@pytest.mark.parametrize('height', [0.0, 36.0])
def test_axes_have_two_coordinates_and_return_to_their_place(tmp_path, height):
    p = folder(tmp_path, height); path = tmp_path / 'model.ifc'; export_drawing(tmp_path, path)
    model = ifcopenshell.open(str(path))
    axes = model.by_type('IfcGridAxis'); assert len(axes) == 3
    assert {len(q.Coordinates) for a in axes for q in a.AxisCurve.Points} == {2}
    log = ifcopenshell.validate.json_logger(); ifcopenshell.validate.validate(model, log, express_rules=True)
    assert not [s for s in log.statements if 'IfcGridAxis' in str(s)]
    want = {g['label']: g['points_in'] for g in p['reference_system']['grids']}
    read = check.read_ifc(path)['grids']
    back = {r['label']: [[v / INCH for v in q] for q in r['points_m']] for r in grids(model, 1.0)}
    for label, points in want.items():
        for a, b, c in zip(points, read[label], back[label]):
            assert b == pytest.approx(a, abs=1e-6) and c == pytest.approx(a, abs=1e-3)


def test_axes_at_several_heights_are_refused():
    from steltic_openbim.ifc_export import grid_height
    assert grid_height([dict(points_in=[(0, 0), (1, 0)])]) == 0.0
    with pytest.raises(ValueError, match='one height'):
        grid_height([dict(points_in=[(0, 0, 0), (1, 0, 0)]), dict(points_in=[(0, 0, 12), (1, 0, 12)])])


def test_reader_does_not_accept_an_axis_with_three_coordinates_and_sees_a_moved_one(tmp_path):
    folder(tmp_path); path = tmp_path / 'model.ifc'; export_drawing(tmp_path, path)
    model = ifcopenshell.open(str(path)); a = next(x for x in model.by_type('IfcGridAxis') if x.AxisTag == 'A')
    a.AxisCurve.Points[1].Coordinates = (1.0, 1.0, 0.0); model.write(str(tmp_path / 'three.ifc'))
    assert check.read_ifc(tmp_path / 'three.ifc')['grids']['A'] is None
    a.AxisCurve.Points[1].Coordinates = (1.0, 1.0)
    g = model.by_type('IfcGrid')[0]; g.ObjectPlacement.RelativePlacement.Location.Coordinates = (0.0, 0.0, 0.5); model.write(str(tmp_path / 'moved.ifc'))
    assert check.read_ifc(tmp_path / 'moved.ifc')['grids']['1'][0][2] == pytest.approx(0.5 / INCH)


def area(P):
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(P, P[1:] + P[:1])) / 2.0


def volume(faces):
    """Signed volume of a closed solid; positive when its faces point outwards."""
    v = 0.0
    for f in faces:
        for b, c in zip(f[1:], f[2:]):
            a = f[0]; v += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6.0
    return v


@pytest.mark.parametrize('family', ['channel', 'z'])
@pytest.mark.parametrize('kw', [dict(), dict(lip_inside=True), dict(lip_angle_deg=130.0), dict(lip_angle_deg=50.0)])
def test_every_strip_of_a_lipped_section_faces_outwards(family, kw):
    q = dict(id='P', family=family, dimensions=dict(d=8.0, b=2.5, t=0.0566, lip=0.625, r=0.0849), **kw)
    for s in strips(q, {}):
        assert area(s) > 0 and volume(extrude(s, [0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [0.0, 1.0, 0.0])) == pytest.approx(10.0 * area(s))


def test_a_composite_moves_the_grid_of_a_part_once(tmp_path):
    from steltic_openbim.cfs_composite import merge_ifc
    parts = [dict(id=i, job='JOB-' + i, title='Part ' + i, origin_in=o) for i, o in (('A', [0.0, 0.0, 0.0]), ('B', [600.0, 120.0, 0.0]))]
    for part in parts:
        d = tmp_path / 'parts' / part['id']; d.mkdir(parents=True); p = folder(d); export_drawing(d, d / 'model.ifc')
    merge_ifc(tmp_path, dict(name='Two parts'), parts)
    rows = [r for r in grids(ifcopenshell.open(str(tmp_path / 'model.ifc')), 1.0) if r['label'] == '1']; first = sorted([v / INCH for v in r['points_m'][0]] for r in rows)
    want = p['reference_system']['grids'][2]['points_in'][0]
    assert first == [pytest.approx([w + v for w, v in zip(want, part['origin_in'])], abs=1e-3) for part in parts]
