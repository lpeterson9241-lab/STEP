"""Viewport-only sampling budgets; never modify source CAD or optical data."""
import numpy as np


def preview_face_indices(count, component_count=1, detailed=False):
    if count<=0:return np.empty(0,dtype=int)
    budget=75000 if detailed else max(64,min(12000,48000//max(1,component_count)))
    if count<=budget:return np.arange(count)
    return np.linspace(0,count-1,budget,dtype=int)
