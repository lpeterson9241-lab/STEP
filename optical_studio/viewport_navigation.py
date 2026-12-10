"""Bounded camera magnification; no geometry changes."""
import math
def zoom_factor(current, multiplier):
    if not all(math.isfinite(v) and v>0 for v in (current,multiplier)):
        raise ValueError('Zoom must be positive and finite')
    return min(50.,max(.1,current*multiplier))
