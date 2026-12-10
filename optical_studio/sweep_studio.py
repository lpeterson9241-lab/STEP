"""General optical characterization sweeps, separate from the nominal project."""
from dataclasses import replace
from copy import deepcopy
from itertools import product
from pathlib import Path
import json,csv,math
import numpy as np
from .native_imaging import simulate,export_result,project_imaging_defaults
from .operating_profiles import resolve_profile
from .signature_exchange import export_responses

SETTING_NAMES={'wavelength_um','field_x_deg','field_y_deg','focus_offset_mm','pixel_pitch_um','prf_pixels','pupil_samples','fft_padding','entrance_diameter_mm','entrance_obscuration_mm'}
INT_SETTINGS={'prf_pixels','pupil_samples','fft_padding'}


def available_axes(project):
    axes=sorted('settings.'+k for k in SETTING_NAMES)+['profile']
    for c in project.components:
        prefix='components.'+c.id+'.'
        axes.extend(prefix+k for k in ('position.x','position.y','position.z','rotation.x','rotation.y','rotation.z','material'))
        axes.extend(prefix+'params.'+k for k,v in c.params.items() if isinstance(v,(int,float)) and not isinstance(v,bool))
    return axes


def axis_values(axis):
    if 'values' in axis:
        v=axis['values'];
        if not isinstance(v,list) or not v or len(v)>1000:raise ValueError('values must be a nonempty list of at most 1000 entries')
        return v
    steps=axis.get('steps')
    if not isinstance(steps,int) or isinstance(steps,bool) or not 1<=steps<=1000:raise ValueError('steps must be 1–1000')
    start,stop=float(axis['start']),float(axis['stop'])
    if not math.isfinite(start) or not math.isfinite(stop):raise ValueError('Range must be finite')
    return np.linspace(start,stop,steps).tolist()


def numeric(v):
    if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v):raise ValueError('Expected finite number')
    return float(v)


def _plan_parts(project,plan):
    axes=plan.get('axes',[]); names=[a['path'] for a in axes]
    formats=plan.get('response_formats',[])
    if not isinstance(formats,list) or not set(formats)<={'h5','npy','npz','csv'}:raise ValueError('Invalid response_formats')
    if len(set(names))!=len(names) or any(n not in available_axes(project) for n in names):raise ValueError('Duplicate or unsupported axis path')
    values=[axis_values(a) for a in axes]
    mode=plan.get('strategy','grid')
    if mode=='grid':count=math.prod(map(len,values))
    elif mode=='one_at_a_time':count=1+sum(map(len,values))
    else:raise ValueError('strategy must be grid or one_at_a_time')
    if not 1<=count<=1000:raise ValueError('Sweep requires 1–1000 cases')
    return mode,names,values,count


def case_count(project,plan):
    """Validate plan structure and count cases without allocating case dictionaries."""
    return _plan_parts(project,plan)[-1]


def case_plan(project,plan):
    mode,names,values,count=_plan_parts(project,plan)
    if mode=='grid':return [dict(zip(names,v)) for v in product(*values)]
    return [{}]+[{n:v} for n,vs in zip(names,values) for v in vs]


def apply_case(project,base,changes):
    p=deepcopy(project); profile=changes.get('profile')
    if profile not in (None,'nominal'):p=resolve_profile(p,profile)[0]
    lookup={c.id:c for c in p.components}; settings={}; field=list(base.field_xy_deg)
    for path,value in changes.items():
        if path=='profile':continue
        parts=path.split('.')
        if parts[0]=='settings':
            k=parts[1];v=numeric(value)
            if k in ('field_x_deg','field_y_deg'):field[int(k=='field_y_deg')]=v
            elif k in INT_SETTINGS:
                if not v.is_integer():raise ValueError(f'{k} must be integral')
                settings[k]=int(v)
            else:settings[k]=None if k=='entrance_diameter_mm' and v==0 else v
        else:
            c=lookup[parts[1]];k=parts[2]
            if k=='material':
                if value not in p.material_library:raise ValueError('Unknown material')
                c.material=value
            elif k in ('position','rotation'):
                if any(r['target_id']==c.id for r in p.constraints):raise ValueError(f'{c.name} pose is controlled by a placement constraint')
                getattr(c,k)['xyz'.index(parts[3])]=numeric(value)
            elif k=='params':
                key=parts[3];v=numeric(value)
                if any(r['target_id']==c.id and r['target_param']==key for r in p.links):raise ValueError(f'{c.name}.{key} is controlled by a parameter dependency')
                if key in ('arm_count','vane_count'):
                    if not v.is_integer():raise ValueError('Count must be integral')
                    v=int(v)
                c.params[key]=v
    # Explicit pose/profile state must not be silently overwritten by constraint application.
    if any(path.startswith('components.') for path in changes):
        p.apply_links()
        if profile in (None,'nominal'):
            from .constraints import apply_constraints
            apply_constraints(p)
    p.validate();s=replace(base,field_xy_deg=tuple(field),**settings);s.validate();return p,s


def run_plan(project,plan,folder,base=None,progress=None):
    base=base or project_imaging_defaults(project);cases=case_plan(project,plan)
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    if any(folder.iterdir()):raise ValueError('Choose an empty sweep directory')
    project.save(folder/'source_project.json');(folder/'sweep_plan.json').write_text(json.dumps(plan,indent=2),encoding='utf-8')
    rows=[];entries=[]
    def ledger():
        keys=list(dict.fromkeys(k for r in rows for k in r)) or ['case_id','status']
        with (folder/'sweep_metrics.csv').open('w',newline='',encoding='utf-8') as f:
            w=csv.DictWriter(f,fieldnames=keys);w.writeheader();w.writerows(rows)
        (folder/'signature_manifest.json').write_text(json.dumps({'planned_cases':len(cases),'processed_cases':len(rows),'path_base':'manifest directory','optical_signatures':entries},indent=2),encoding='utf-8')
    ledger()
    for i,changes in enumerate(cases):
        if progress and progress(i,len(cases)) is False:break
        name=f'case_{i+1:04d}';row={'case_id':name,**changes}
        try:
            p,s=apply_case(project,base,changes);r=simulate(p,s)
            path=export_result(r,folder,name)
            formats=plan.get('response_formats',[])
            if formats:export_responses(r,folder/'responses',name,formats)
            p.save(folder/(name+'_project.json'))
            row.update(status='ok',path=path.name,**{k:v for k,v in r['metrics'].items() if isinstance(v,(int,float))})
            entries.append({'name':name,'path':path.name,'hdf5_dataset':'prf','field_x_deg':s.field_xy_deg[0],'field_y_deg':s.field_xy_deg[1],'wavelength_um':s.wavelength_um,'pixel_pitch_um':s.pixel_pitch_um,'settings':r['settings'],'changes':changes})
        except Exception as e:row.update(status='failed',error=str(e))
        rows.append(row);ledger()
    if progress:progress(len(rows),len(cases))
    return rows
