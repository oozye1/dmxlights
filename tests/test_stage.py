from dmxlights.patch import Patch, PatchedFixture, default_patch
from dmxlights.profiles import builtin_profile
from dmxlights.stage import (
    HEAD_PAN_SPEED,
    LASER_ON_MODE,
    NO_WINDOW_POSE,
    HeadIntent,
    OutputStage,
)
from dmxlights.venue import (
    HeadConfig,
    LaserSetup,
    MovementWindow,
    VenueConfig,
    default_venue,
)

VENUE = VenueConfig(
    "t",
    MovementWindow(64, 192, 32, 96),
    {"head1": HeadConfig(), "head2": HeadConfig(invert_pan=True)},
    LaserSetup(pattern=5, size=10, colour=20, h_pos=70, v_pos=80),
)


def intent(**kw) -> HeadIntent:
    base = dict(pan=0.5, tilt=0.5, dimmer=0.0, red=0.0, green=0.0, blue=0.0, white=0.0, strobe=0.0)
    base.update(kw)
    return HeadIntent(**base)


def render(stage=None, venue=VENUE, heads=None, laser_on=False, blackout=False, strobe_enabled=False, overrides=None):
    stage = stage or OutputStage(default_patch())
    return stage.render(venue, heads or {}, laser_on, blackout, strobe_enabled, overrides or {})


def test_frame_is_512_bytes():
    assert len(render()) == 512


def test_laser_off_by_default():
    f = render(laser_on=False)
    assert f[20:30] == bytes(10)


def test_laser_on_is_manual_mode_with_setup_values():
    f = render(laser_on=True)
    assert f[20] == LASER_ON_MODE == 96
    assert f[21] == 5 and f[27] == 10 and f[28] == 20 and f[25] == 70 and f[26] == 80


def test_blackout_forces_laser_off():
    assert render(laser_on=True, blackout=True)[20] == 0


def test_laser_channels_clamped_even_if_venue_is_bad():
    bad = VenueConfig("t", VENUE.window, VENUE.heads, LaserSetup(h_pos=200, v_pos=255, rotation=250, size=200, colour=250))
    f = render(venue=bad, laser_on=True)
    assert all(f[20 + i] <= 127 for i in (2, 3, 4, 5, 6))
    assert f[27] <= 63 and f[28] <= 127


def test_macro_always_zero_even_with_override():
    f = render(overrides={"head1": {"macro": 255}, "head2": {"macro": 100}})
    assert f[9] == 0 and f[19] == 0


def test_pan_stays_in_window():
    for v in (0.0, 0.5, 1.0, -3.0, 9.0, float("nan")):
        f = render(heads={"head1": intent(pan=v, tilt=v)})
        assert 64 <= f[0] <= 192 and 32 <= f[1] <= 96


def test_invert_pan():
    f = render(heads={"head1": intent(pan=0.0), "head2": intent(pan=0.0)})
    assert f[0] == 64 and f[10] == 192


def test_invert_tilt():
    v = VenueConfig("t", VENUE.window, {"head1": HeadConfig(invert_tilt=True), "head2": HeadConfig()}, VENUE.laser)
    f = render(venue=v, heads={"head1": intent(tilt=0.0), "head2": intent(tilt=0.0)})
    assert f[1] == 96 and f[11] == 32


def test_no_window_holds_pose_dark():
    f = render(venue=default_venue(), heads={"head1": intent(pan=1, dimmer=1, red=1)})
    assert (f[0], f[1], f[3], f[5]) == (*NO_WINDOW_POSE, 0, 0)


def test_dimmer_and_colours_pass_through_with_window():
    f = render(heads={"head1": intent(dimmer=1.0, red=1.0, green=0.5, blue=0.0, white=1.0)})
    assert f[3] == 255 and f[5] == 255 and f[6] in (127, 128) and f[7] == 0 and f[8] == 255


def test_blackout_dark_but_pose_held():
    stage = OutputStage(default_patch())
    render(stage, heads={"head1": intent(pan=1.0, tilt=1.0, dimmer=1.0, red=1.0)})
    f = render(stage, heads={"head1": intent(pan=0.0, dimmer=1.0, red=1.0)}, blackout=True)
    assert f[0] == 192 and f[1] == 96
    assert f[3] == 0 and f[4] == 0 and f[5:9] == bytes(4)


def test_strobe_zero_unless_enabled():
    heads = {"head1": intent(strobe=1.0, dimmer=1.0)}
    assert render(heads=heads, strobe_enabled=False)[4] == 0
    assert render(heads=heads, strobe_enabled=True)[4] > 0


def test_overrides_ignored_for_laser():
    f = render(overrides={"laser": {"mode": 200, "pattern": 100}})
    assert f[20:30] == bytes(10)


def test_overrides_ignored_in_blackout():
    f = render(overrides={"head1": {"dimmer": 200}}, blackout=True)
    assert f[3] == 0


def test_override_bypasses_window_and_works_without_window():
    f = render(venue=default_venue(), overrides={"head1": {"pan": 10, "dimmer": 50}})
    assert f[0] == 10 and f[3] == 50


def test_override_clamped_to_byte():
    f = render(overrides={"head1": {"dimmer": 999, "red": -5}})
    assert f[3] == 255 and f[5] == 0


def test_unknown_override_channel_ignored():
    render(overrides={"head1": {"nope": 5}, "ghost": {"pan": 5}})


def test_pan_speed_fixed():
    assert render()[2] == HEAD_PAN_SPEED == 128


def test_generic_fixture_override_passes_through():
    patch = Patch([PatchedFixture("g", builtin_profile("generic16"), 1)])
    f = render(OutputStage(patch), overrides={"g": {"ch3": 77}})
    assert f[2] == 77
    assert render(OutputStage(patch), overrides={"g": {"ch3": 77}}, blackout=True)[2] == 0


def test_par_is_driven_only_by_the_explorer_and_goes_dark_in_blackout():
    from dmxlights.patch import default_patch
    from dmxlights.venue import default_venue

    stage = OutputStage(default_patch())
    ov = {"par": {"ch1": 200, "ch4": 90}}
    frame = stage.render(default_venue(), {}, False, False, False, ov)
    assert (frame[30], frame[33]) == (200, 90)
    assert stage.render(default_venue(), {}, False, True, False, ov)[30:46] == bytes(16)
    assert stage.render(default_venue(), {}, False, False, False, {})[30:46] == bytes(16)


# -- laser dance ---------------------------------------------------------------
WILD = LaserSetup(pattern=100, size=63, colour=250, rotation=250, h_flip=200, v_flip=255, h_pos=1, v_pos=2, dots_lines=200)


def test_dance_changes_only_animated_channels_and_keeps_limits():
    f = OutputStage(default_patch()).render(VENUE, {}, True, False, False, {}, dance=WILD, checked=frozenset({20}))
    assert f[20] == LASER_ON_MODE
    assert f[21] == 100 and f[28] == 127
    assert (f[22], f[23], f[24]) == (127, 127, 127)
    assert (f[25], f[26], f[29]) == (70, 80, 0)  # aim and dots come from the venue
    assert f[27] == 63  # a pattern is never bigger than set up (larger value = smaller pattern)


def test_dance_size_never_bigger_than_set_up():
    f = OutputStage(default_patch()).render(VENUE, {}, True, False, False, {}, dance=LaserSetup(size=0))
    assert f[27] == 10


def test_dance_cannot_turn_the_laser_on():
    stage = OutputStage(default_patch())
    assert stage.render(VENUE, {}, False, False, False, {}, dance=WILD)[20:30] == bytes(10)
    assert stage.render(VENUE, {}, True, True, False, {}, dance=WILD)[20:30] == bytes(10)


# -- par can sound mode --------------------------------------------------------
def par(blackout=False, par_sound=True, overrides=None):
    stage = OutputStage(default_patch())
    return stage.render(VENUE, {}, False, blackout, False, overrides or {}, par_sound=par_sound)[30:46]


def test_par_sound_mode_sets_only_channel_6():
    assert par() == bytes(5) + b"\xff" + bytes(10)


def test_par_sound_mode_off_in_blackout():
    assert par(blackout=True) == bytes(16)


def test_explorer_slider_wins_over_par_sound_mode():
    assert par(overrides={"par": {"ch6": 0}})[5] == 0


def test_sweep_moves_only_the_side_aim_and_is_clamped():
    stage = OutputStage(default_patch())
    base = stage.render(VENUE, {}, True, False, False, {})
    for want in (-999, -5, 0, 5, 999):
        f = stage.render(VENUE, {}, True, False, False, {}, sweep=want)
        assert f[25] == 70 + max(-24, min(24, want)) and f[26] == base[26]
    assert stage.render(VENUE, {}, False, False, False, {}, sweep=20)[20:30] == bytes(10)
