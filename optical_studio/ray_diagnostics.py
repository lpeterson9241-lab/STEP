"""Case-aware geometrical plots, independent of Qt."""
from pathlib import Path
import json
import numpy as np
import h5py
from .model import Project
from .geometry import preview_surfaces
from .assembly import world_matrix

def draw_batch(figure,folder,rows,selected=None,ray_count=48):
    folder=Path(folder);figure.clear();ax=figure.add_subplot(111,projection='3d')
    good=[r for r in rows if r['status']=='ok']; cases=good[:20] if selected is None else [good[selected]]
    points=[]
    if cases:
        case=cases[0]['case_id'];path=folder/(case+'_project.json')
        project=Project.load(path if path.exists() else folder/'source_project.json')
        with h5py.File(folder/cases[0]['path'],'r') as h: meta=json.loads(h.attrs['metadata_json'])
        for c in project.components:
            if not c.enabled:continue
            w=world_matrix(project,c.id)
            if c.id==meta.get("detector_component_id"):w=np.asarray(meta["detector_transform"])
            if c.kind=='cad':
                try:
                    from .cad_exchange import tessellate_component
                    v,f=tessellate_component(c,tolerance=.75);v=np.asarray(v)@w[:3,:3].T+w[:3,3];f=np.asarray(f);ax.plot_trisurf(*v.T,triangles=f[::max(1,len(f)//4000)],alpha=.15,color='gray');points.append(v)
                except Exception:continue
            else:
                for xyz in preview_surfaces(c,w) or []:
                    ax.plot_surface(*xyz,alpha=.22,color='steelblue',linewidth=0);points.append(np.stack(xyz,axis=-1).reshape(-1,3))
    for i,r in enumerate(cases):
        with h5py.File(folder/r['path'],'r') as h:
            s=json.loads(h.attrs['metadata_json'])['settings'];label=f"{r['case_id']} | {s['wavelength_um']:g} µm | {s['field_xy_deg']}°"
            if 'rays_world_xyz_mm' in h:
                rays=h['rays_world_xyz_mm'];ids=np.linspace(0,len(rays)-1,min(ray_count,len(rays)),dtype=int)
                for j,k in enumerate(ids):
                    ray=rays[k];ax.plot(*ray.T,color=f'C{i%10}',alpha=.7,lw=.8,label=label if j==0 else None);points.append(ray)
            if 'blocked_rays_world_xyz_mm' in h:
                g=h['blocked_rays_world_xyz_mm'];keys=list(g);ids=np.linspace(0,len(keys)-1,min(ray_count,len(keys)),dtype=int)
                for j,k in enumerate(ids):
                    ray=g[keys[k]][...];ax.plot(*ray.T,color='firebrick',ls='--',alpha=.65,lw=.8,label='Blocked (sample)' if i==j==0 else None);ax.scatter(*ray[-1],marker='x',color='firebrick',s=9);points.append(ray)
    if points:
        a=np.concatenate(points);a=a[np.isfinite(a).all(axis=1)];lo=a.min(axis=0);hi=a.max(axis=0);center=(lo+hi)/2;half=max((hi-lo).max()/2,1)*1.05
        ax.set(xlim=(center[0]-half,center[0]+half),ylim=(center[1]-half,center[1]+half),zlim=(center[2]-half,center[2]+half));ax.set_box_aspect((1,1,1))
    ax.set(xlabel='X (mm)',ylabel='Y (mm)',zlabel='Z (mm)',title='World-coordinate rays | equal physical scale')
    if ax.get_legend_handles_labels()[0]:ax.legend(fontsize=7,loc='upper left')
    return ax
