"""Overall width of zee sections in the delivery check and on the drawings, for lips turned inward and lips sloping outward."""
import pytest

from steltic_openbim import cfs_delivery_verification as check
from steltic_openbim.cfs_native_portal import profile_extents
from steltic_openbim.pilots.geometry import strips


def zee(t=0.0566, lip=0.625, **kw):
    return dict(id='Z', family='z', dimensions=dict(d=8.0, b=2.5, lip=lip, t=t, r=0.0849), **kw)


def modelled(profile):
    xs = [p[0] for strip in strips(profile, {}) for p in strip]
    return max(xs) - min(xs)


@pytest.mark.parametrize('t', [0.0566, 0.0713, 0.1017])
def test_lips_within_the_flange_keep_the_width_2b_minus_t(t):
    q = zee(t, lip_inside=True, lip_angle_deg=50.0)
    assert check.section_envelope(q, {}) == (pytest.approx(5.0 - t), 8.0)
    assert modelled(q) == pytest.approx(5.0 - t)


@pytest.mark.parametrize('t, width', [(0.0566, 5.7902), (0.1017, 5.7797)])
def test_lips_sloping_outward_reach_beyond_the_flange(t, width):
    q = zee(t, lip_inside=False, lip_angle_deg=130.0)
    assert check.section_envelope(q, {}) == (pytest.approx(width, abs=1e-4), 8.0)


@pytest.mark.parametrize('kw', [dict(), dict(lip=0.0), dict(lip_angle_deg=130.0), dict(lip_angle_deg=50.0), dict(lip_angle_deg=130.0, lip_inside=True), dict(lip=1.0, lip_angle_deg=135.0)])
def test_check_drawing_and_model_agree_on_every_declared_lip(kw):
    q = zee(**kw)
    assert check.section_envelope(q, {})[0] == pytest.approx(modelled(q), abs=1e-9)
    assert profile_extents(q, {}) == (pytest.approx(modelled(q), abs=1e-9), 8.0)


def test_a_wrong_lip_is_still_a_wrong_width():
    """The check must not follow the model: a zee drawn with another lip than declared differs by more than the tolerance."""
    declared = zee(lip_angle_deg=130.0)
    for wrong in (zee(lip_angle_deg=90.0), zee(lip_angle_deg=50.0), zee(lip=0.75, lip_angle_deg=130.0), zee(lip=0.5, lip_angle_deg=130.0)):
        assert abs(modelled(wrong) - check.section_envelope(declared, {})[0]) > check.TOL_IN
