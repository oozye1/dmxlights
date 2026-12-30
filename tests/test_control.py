import pytest

from dmxlights.control import ControlState


def test_defaults():
    c = ControlState()
    assert c.laser_on is False and c.blackout is False
    assert c.strobe_enabled is False and c.mode == "auto"


def test_blackout_kills_laser():
    c = ControlState()
    assert c.set_laser(True) is True and c.laser_on is True
    c.engage_blackout()
    assert c.laser_on is False and c.blackout is True


def test_laser_refused_during_blackout():
    c = ControlState()
    c.engage_blackout()
    assert c.set_laser(True) is False
    assert c.laser_on is False


def test_mode_change_never_arms_laser():
    c = ControlState()
    c.set_mode("calm")
    c.set_mode("auto")
    c.set_strobe(True)
    assert c.laser_on is False


def test_bad_mode_rejected():
    with pytest.raises(ValueError):
        ControlState().set_mode("disco")


def test_release_blackout_does_not_rearm_laser():
    c = ControlState()
    c.set_laser(True)
    c.engage_blackout()
    c.release_blackout()
    assert c.laser_on is False and c.blackout is False


def test_reset_laser():
    c = ControlState()
    c.set_laser(True)
    c.reset_laser()
    assert c.laser_on is False


def test_override_value_clamped():
    c = ControlState()
    c.set_override("head1", "pan", 999)
    c.set_override("head1", "tilt", -4)
    assert c.overrides()["head1"] == {"pan": 255, "tilt": 0}


def test_overrides_returns_copy_and_clear_works():
    c = ControlState()
    c.set_override("head1", "pan", 5)
    c.overrides()["head1"]["pan"] = 99
    assert c.overrides()["head1"]["pan"] == 5
    c.clear_overrides()
    assert c.overrides() == {}


def test_page_loss_switches_laser_off():
    c = ControlState()
    c.touch(0)
    c.set_laser(True)
    c.check_page(now=6)
    assert c.laser_on is False


def test_page_present_keeps_laser():
    c = ControlState()
    c.touch(0)
    c.set_laser(True)
    c.touch(4)
    c.check_page(now=6)
    assert c.laser_on is True


def test_never_seen_page_does_not_arm_anything():
    c = ControlState()
    c.check_page(now=100)
    assert c.laser_on is False


def test_snapshot_keys():
    c = ControlState()
    assert set(c.snapshot()) == {"laser_on", "blackout", "mode", "strobe_enabled", "dance", "drops", "mood", "move", "mood_colours", "sweep", "checking", "off", "no_strobe", "builtin", "page_seen"}
    assert c.snapshot()["page_seen"] is False
    c.touch(1)
    assert c.snapshot()["page_seen"] is True


def test_dance_off_at_start_and_never_arms_laser():
    c = ControlState()
    assert c.dance is False
    c.set_dance(True)
    assert c.dance is True and c.laser_on is False


def test_sweep_off_at_start_and_cleared_with_the_laser():
    import pytest
    c = ControlState()
    assert c.sweep is None
    c.set_sweep("fan"); assert c.sweep == "fan" and c.laser_on is False
    c.reset_laser(); assert c.sweep is None
    c.set_sweep("sweep"); c.engage_blackout(); assert c.sweep is None
    with pytest.raises(ValueError):
        c.set_sweep("wild")


def test_laser_off_clears_the_sweep():
    c = ControlState()
    c.set_laser(True)
    c.set_sweep("fan")
    c.set_laser(False)
    c.set_laser(True)
    assert c.sweep is None
