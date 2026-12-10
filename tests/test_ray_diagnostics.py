import numpy as np
import pytest
from dataclasses import replace
from optical_studio.native_imaging import reference_telescope,simulate,project_imaging_defaults,export_result
from optical_studio.model import component
from optical_studio.saved_results import load_saved_result
from optical_studio.wavefront_fit import export_fit
from optical_studio.ray_diagnostics import draw_batch
from matplotlib.figure import Figure

def test_blocked_ray_paths_and_export(tmp_path):
    p=reference_telescope('paraboloid');s=replace(project_imaging_defaults(p),pupil_samples=33)
    p.components.append(component('housing','Test stop',(0,0,250),outer_diameter=60,inner_diameter=40,length=5))
    r=simulate(p,s);assert r['metrics']['detector_rays']==509
    assert r['blocked_rays']
    for ray in r['blocked_rays'].values():
        x,y,z=ray[-1];assert 247.4999<=z<=252.5001;assert 19.9999<=np.hypot(x,y)<=30.0001
    path=export_result(r,tmp_path);loaded=load_saved_result(path)
    assert len(loaded['blocked_rays'])==len(r['blocked_rays'])
    p.save(tmp_path/'source_project.json');ax=draw_batch(Figure(),tmp_path,[{'case_id':'case_0001','path':path.name,'status':'ok'}]);assert len(ax.lines)>0
    assert np.ptp(ax.get_xlim())==pytest.approx(np.ptp(ax.get_zlim()))
    assert (tmp_path/'case_0001_zernike.csv').exists()

def test_zero_coefficients_visible(tmp_path):
    from optical_studio.imaging_plots import plot_result
    p=reference_telescope('paraboloid');r=simulate(p,replace(project_imaging_defaults(p),pupil_samples=33));f=plot_result(r,'Zernike fit');assert len(f.axes[0].tables)==1
    data=export_fit(r,tmp_path,'ideal');assert len(data['fit']['coefficients_waves'])==11
    assert max(map(abs,data['fit']['coefficients_waves'].values()))<1e-9
