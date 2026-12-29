import pytest

from dmxlights.patch import Patch, PatchedFixture, PatchError, default_patch
from dmxlights.profiles import builtin_profile

G = builtin_profile("gwong_80w")


def test_default_patch_addresses():
    p = default_patch()
    assert p.channel("head1", "pan") == 1
    assert p.channel("head2", "pan") == 11
    assert p.channel("laser", "mode") == 21
    assert p.channel("par", "ch1") == 31
    assert p.channel("par2", "dimmer") == 51 and p.channel("par3", "mode") == 66
    assert p.channels_used == 67


def test_overlap_rejected():
    with pytest.raises(PatchError):
        Patch([PatchedFixture("a", G, 1), PatchedFixture("b", G, 5)])


def test_past_512_rejected():
    with pytest.raises(PatchError):
        Patch([PatchedFixture("a", G, 508)])


def test_address_zero_rejected():
    with pytest.raises(PatchError):
        Patch([PatchedFixture("a", G, 0)])


def test_duplicate_names_rejected():
    with pytest.raises(PatchError):
        Patch([PatchedFixture("a", G, 1), PatchedFixture("a", G, 11)])
