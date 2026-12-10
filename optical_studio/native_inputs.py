"""Shared list parsing for native imaging. First value is the single-case setting."""
from dataclasses import replace
from itertools import product
from math import prod
from .sweep_inputs import parse_list
from .sweep_studio import INT_SETTINGS

def native_plan(base, texts, paired_fields=None, profiles=None):
    axes=[]
    for key,text in texts.items():
        values=parse_list(text)
        if key in INT_SETTINGS:
            if any(not v.is_integer() for v in values):raise ValueError(key+' requires integers')
            values=list(map(int,values))
        axes.append({'path':'settings.'+key,'values':values})
    if profiles is not None:axes.append({'path':'profile','values':profiles})
    if paired_fields is not None:
        # Paired fields are handled by the legacy dedicated field batch; independent X/Y axes here.
        raise ValueError('Use Field and wavelength batch for explicit X,Y pairs')
    n=prod(len(a['values']) for a in axes)
    if not 1<=n<=1000:raise ValueError('Require 1–1000 cases')
    # Validate each axis independently before running any cases.
    for a in axes:
        k=a['path'].split('.')[-1]
        if k=='profile':continue
        for v in a['values']:
            if k in ('field_x_deg','field_y_deg'):
                xy=list(base.field_xy_deg);xy[int(k=='field_y_deg')]=v;s=replace(base,field_xy_deg=tuple(xy))
            else:s=replace(base,**{k:None if k=='entrance_diameter_mm' and v==0 else v})
            s.validate()
    return {'strategy':'grid','axes':axes,'response_formats':['h5','npy']},n
