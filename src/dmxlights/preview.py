"""What each light should look like right now, worked out from the DMX frame, for the page."""
from __future__ import annotations

from .patch import Patch


def preview(patch: Patch, frame: bytes) -> dict[str, list[int] | None]:
    """Light name -> [red, green, blue], or None where the app cannot know (the light runs its own show)."""
    out: dict[str, list[int] | None] = {}
    for f in patch.fixtures:
        channels = f.profile.channels
        v = dict(zip(channels, frame[f.address - 1:f.address - 1 + len(channels)]))
        if f.profile.kind == "laser":
            out[f.name] = [255, 40, 40] if v["mode"] >= 64 else [0, 0, 0]
        elif f.profile.kind in ("head", "par"):
            own_show = f.profile.kind == "head" and v["macro"] > 50
            white = v.get("white", 0)
            out[f.name] = None if own_show else [min(255, v[c] + white) * v["dimmer"] // 255 for c in ("red", "green", "blue")]
        else:
            out[f.name] = None if any(v.values()) else [0, 0, 0]
    return out
