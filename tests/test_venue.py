import dataclasses
import json

import pytest

from dmxlights.venue import (
    HeadConfig,
    LaserSetup,
    MovementWindow,
    VenueConfig,
    VenueError,
    VenueStore,
    default_venue,
    load_venue,
    load_venue_or_default,
    save_venue,
)


def good_cfg() -> VenueConfig:
    return VenueConfig(
        name="club",
        window=MovementWindow(64, 192, 32, 96),
        heads={"head1": HeadConfig(), "head2": HeadConfig(invert_pan=True)},
        laser=LaserSetup(pattern=5, size=10, colour=20, h_pos=70, v_pos=80),
    )


def test_roundtrip(tmp_path):
    p = tmp_path / "v.json"
    save_venue(p, good_cfg())
    assert load_venue(p) == good_cfg()


def test_laser_on_never_saved(tmp_path):
    p = tmp_path / "v.json"
    save_venue(p, default_venue())
    assert "laser_on" not in p.read_text()


def _write(tmp_path, cfg):
    p = tmp_path / "v.json"
    save_venue(p, cfg)
    return p


def test_zero_range_window_rejected(tmp_path):
    bad = dataclasses.replace(good_cfg(), window=MovementWindow(100, 100, 0, 90))
    p = tmp_path / "v.json"
    p.write_text(json.dumps({"name": "x", "window": {"pan_min": 100, "pan_max": 100, "tilt_min": 0, "tilt_max": 90},
                             "heads": {}, "laser": {}}))
    with pytest.raises(VenueError):
        load_venue(p)
    with pytest.raises(VenueError):
        VenueStore(tmp_path / "s.json").update(bad)


def test_window_out_of_range_rejected(tmp_path):
    p = tmp_path / "v.json"
    p.write_text(json.dumps({"name": "x", "window": {"pan_min": 0, "pan_max": 300, "tilt_min": 0, "tilt_max": 90},
                             "heads": {}, "laser": {}}))
    with pytest.raises(VenueError):
        load_venue(p)


def test_laser_positions_over_127_rejected(tmp_path):
    p = tmp_path / "v.json"
    p.write_text(json.dumps({"name": "x", "window": None, "heads": {}, "laser": {"h_pos": 200}}))
    with pytest.raises(VenueError):
        load_venue(p)


def test_laser_size_over_63_rejected(tmp_path):
    p = tmp_path / "v.json"
    p.write_text(json.dumps({"name": "x", "window": None, "heads": {}, "laser": {"size": 64}}))
    with pytest.raises(VenueError):
        load_venue(p)


def test_corrupt_file_gives_default(tmp_path):
    p = tmp_path / "v.json"
    p.write_text("{not json")
    cfg, warn = load_venue_or_default(p)
    assert cfg.window is None and warn


def test_missing_file_gives_default(tmp_path):
    cfg, warn = load_venue_or_default(tmp_path / "x.json")
    assert cfg.window is None and warn


def test_valid_file_gives_no_warning(tmp_path):
    p = _write(tmp_path, good_cfg())
    cfg, warn = load_venue_or_default(p)
    assert cfg == good_cfg() and warn is None


def test_invalid_update_keeps_previous(tmp_path):
    store = VenueStore(tmp_path / "s.json")
    store.update(good_cfg())
    bad = dataclasses.replace(good_cfg(), laser=LaserSetup(h_pos=200))
    with pytest.raises(VenueError):
        store.update(bad)
    assert store.get() == good_cfg()


def test_store_persists(tmp_path):
    p = tmp_path / "s.json"
    VenueStore(p).update(good_cfg())
    assert VenueStore(p).get() == good_cfg()


def test_default_has_both_heads_and_no_window():
    d = default_venue()
    assert d.window is None and set(d.heads) == {"head1", "head2"}
