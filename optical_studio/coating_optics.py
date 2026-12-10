"""Local planar coherent film analysis, exp(i kz-i wt), passive isotropic media.
No extrapolation, no invented extinction. Tangential E amplitudes for s and p.
"""
from __future__ import annotations
import numpy as np
import math, hashlib, json
from .catalog import interpolate_nk, validate_physical_record


def complex_index(record, wavelength_um, temperature_K=None):
    n,k=interpolate_nk(record,wavelength_um)
    if temperature_K is not None:
        from .thermo_optics import conditioned_index
        v=conditioned_index(record,wavelength_um,temperature_K); n,k=v['n'],v['k']
        if temperature_K != v['reference_temperature_K'] and k is not None:
            raise ValueError('No temperature-dependent extinction model; use a dataset at the requested temperature')
    if k is None:
        if record.get('assume_lossless') is not True: raise ValueError('Extinction unknown; supply k or explicitly document a lossless approximation')
        k=0.
    return complex(n,k)


def bulk_transmission(k, wavelength_um, length_mm):
    if not all(math.isfinite(v) for v in (k,wavelength_um,length_mm)) or k<0 or wavelength_um<=0 or length_mm<0: raise ValueError('Invalid absorption inputs')
    return math.exp(-4*math.pi*k*length_mm*1000/wavelength_um)


def film_response(wavelength_um, angle_deg, incident, substrate, layers=(), polarization='s'):
    """Stable reflection recursion with forward decaying propagation factors.
    Incident medium must be lossless; T is flux entering semi-infinite substrate.
    """
    if not math.isfinite(wavelength_um) or wavelength_um<=0 or not 0<=angle_deg<90: raise ValueError('Invalid wavelength or angle')
    if polarization not in ('s','p'): raise ValueError('Polarization must be s or p')
    incident,substrate=complex(incident),complex(substrate)
    layers=list(layers); ns=np.array([incident,*[complex(n) for n,d in layers],substrate])
    if not np.isfinite(ns).all() or np.any(ns.real<=0) or np.any(ns.imag<0) or incident.imag!=0: raise ValueError('Passive indices and lossless incident medium required')
    thickness=np.array([float(d) for n,d in layers]);
    if not np.isfinite(thickness).all() or np.any(thickness<0): raise ValueError('Invalid film thickness (nm)')
    kz=np.sqrt(ns**2-(incident.real*np.sin(np.deg2rad(angle_deg)))**2+0j)
    kz=np.where((kz.imag<0)|((kz.imag==0)&(kz.real<0)),-kz,kz)
    if np.any(abs(kz)<1e-14): raise ValueError('Exact critical-angle singularity; evaluate neighboring angles')
    q=kz if polarization=='s' else ns**2/kz
    r=(q[-2]-q[-1])/(q[-2]+q[-1]); t=2*q[-2]/(q[-2]+q[-1])
    for j in range(len(layers)-1,-1,-1):
        phase=np.exp(2j*np.pi*kz[j+1]*thickness[j]/(1000*wavelength_um))
        a=(q[j]-q[j+1])/(q[j]+q[j+1]); b=2*q[j]/(q[j]+q[j+1]); den=1+a*r*phase**2
        t=b*t*phase/den; r=(a+r*phase**2)/den
    R=float(abs(r)**2); T=float(abs(t)**2*q[-1].real/q[0].real); A=1-R-T
    if min(R,T,A)<-1e-8 or not np.isfinite([R,T,A]).all(): raise ValueError('Film calculation violates passive energy balance')
    return dict(R=R,T=T,A=max(0.,A),r=complex(r),t=complex(t),reflection_phase_rad=float(np.angle(r)),transmission_phase_rad=float(np.angle(t)))


def validate_stack(stack, library):
    if not isinstance(stack,dict) or not str(stack.get('source','')).strip(): raise ValueError('Stack source required')
    if stack.get('substrate') not in library: raise ValueError('Unknown substrate dataset')
    if stack.get('incident','vacuum')!='vacuum' and stack.get('incident') not in library: raise ValueError('Unknown incident dataset')
    if not isinstance(stack.get('layers'),list): raise ValueError('Layers must be a list, incident side first')
    for layer in stack['layers']:
        if layer.get('material') not in library: raise ValueError('Unknown film dataset')
        d=float(layer['thickness_nm'])
        if not math.isfinite(d) or d<0: raise ValueError('Invalid film thickness')
    return stack


def evaluate_stack(stack, library, wavelength_um, angle_deg, temperature_K=None):
    validate_stack(stack,library)
    layers=[(complex_index(library[l['material']],wavelength_um,temperature_K),l['thickness_nm']) for l in stack['layers']]
    sub=complex_index(library[stack['substrate']],wavelength_um,temperature_K)
    inc=1 if stack.get('incident','vacuum')=='vacuum' else complex_index(library[stack['incident']],wavelength_um,temperature_K)
    return {pol:film_response(wavelength_um,angle_deg,inc,sub,layers,pol) for pol in ('s','p')}


def fingerprint(record):
    return hashlib.sha256(json.dumps(record,sort_keys=True,allow_nan=False).encode()).hexdigest()


def import_rii_yaml(path):
    """Import one local CC0 RII tabulated nk or n record; reject other formula types."""
    import yaml
    from pathlib import Path
    raw=Path(path).read_bytes(); doc=yaml.safe_load(raw)
    entries=doc.get('DATA',[])
    if len(entries)!=1 or entries[0].get('type') not in ('tabulated nk','tabulated n'): raise ValueError('Only single tabulated n or nk YAML records supported; use CSV for other forms')
    nk=entries[0]['type']=='tabulated nk'; samples=[]
    for line in entries[0]['data'].splitlines():
        if not line.strip(): continue
        v=list(map(float,line.split()))
        if len(v)!=(3 if nk else 2): raise ValueError('Unexpected number of columns')
        samples.append(dict(zip(('wavelength_um','n','k'),v)))
    if not samples or any(not math.isfinite(s['n']) or s['n']<=0 or not math.isfinite(s['wavelength_um']) or s['wavelength_um']<=0 for s in samples) or any(a['wavelength_um']>=b['wavelength_um'] for a,b in zip(samples,samples[1:])): raise ValueError('Invalid spectral data')
    rec={'source':str(doc.get('REFERENCES','')).strip(),'note':str(doc.get('COMMENTS','')),'status':'imported_reference_not_lot_certified','source_file_sha256':hashlib.sha256(raw).hexdigest(), 'spectral_constants' if nk else 'refractive_index_samples':samples}
    if not rec['source']: raise ValueError('Source reference required')
    validate_physical_record(rec,'material');return rec


def spectral_study(stack, library, wavelengths, angles, thickness_scales=(1.,), temperature_K=None):
    """Independent coupon study; thickness scale is a manufacturing sensitivity axis."""
    from copy import deepcopy
    wavelengths,angles,thickness_scales=list(wavelengths),list(angles),list(thickness_scales)
    if not wavelengths or not angles or not thickness_scales or len(wavelengths)*len(angles)*len(thickness_scales)>10000: raise ValueError('Study must contain 1–10000 cases')
    rows=[]
    for scale in thickness_scales:
        if not math.isfinite(scale) or scale<=0: raise ValueError('Positive thickness scale required')
        case=deepcopy(stack)
        for layer in case['layers']: layer['thickness_nm']=float(layer['thickness_nm'])*scale
        for w in wavelengths:
            for a in angles:
                for pol,v in evaluate_stack(case,library,w,a,temperature_K).items():
                    rows.append(dict(wavelength_um=w,angle_deg=a,thickness_scale=scale,polarization=pol,**{k:v[k] for k in ('R','T','A','reflection_phase_rad','transmission_phase_rad')}))
    return rows


def export_study(folder, stack, library, rows):
    import csv
    from pathlib import Path
    folder=Path(folder); folder.mkdir(parents=True,exist_ok=True)
    names={stack['substrate'],*[l['material'] for l in stack['layers']]}
    if stack.get('incident','vacuum')!='vacuum': names.add(stack['incident'])
    records={n:library[n] for n in sorted(names)}
    (folder/'coating_study.json').write_text(json.dumps({'stack':stack,'datasets':records,'dataset_sha256':{n:fingerprint(r) for n,r in records.items()},'convention':'exp(i kz-i wt); T is flux entering semi-infinite substrate; A is film loss','rows':rows},indent=2,allow_nan=False))
    with (folder/'coating_study.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    return folder
