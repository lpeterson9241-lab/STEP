import numpy as np
import pytest
from optical_studio.native_imaging import ImagingSettings,reference_telescope,simulate,project_imaging_defaults
from optical_studio.native_inputs import native_plan
from optical_studio.obstructions import triangle_hit
from optical_studio.wavefront_fit import fit_low_order
from optical_studio.sweep_studio import run_plan

def test_list_plan(tmp_path):
    p=reference_telescope('paraboloid');b=project_imaging_defaults(p)
    plan,n=native_plan(b,{'wavelength_um':'.55,.65','field_x_deg':'0,.01','pupil_samples':'33'},profiles=['nominal'])
    assert n==4
    rows=run_plan(p,plan,tmp_path,base=b)
    assert len(rows)==4 and all(r['status']=='ok' for r in rows)
    for k,v in [('pupil_samples','32'),('fft_padding','2.5'),('wavelength_um','0'),('field_y_deg','30'),('pixel_pitch_um','5,')]:
        with pytest.raises(ValueError):native_plan(b,{k:v})

def test_triangle_segment():
    tri=np.array([[[-1,-1,0],[1,-1,0],[0,1,0]]],float)
    p=np.array([[0,0,1],[2,0,1],[0,0,1]],float);d=np.tile([0.,0.,-1.],(3,1))
    assert triangle_hit(p,d,np.array([2.,2.,.5]),tri).tolist()==[True,False,False]

def test_zernike():
    u=np.linspace(-1,1,33);x,y=np.meshgrid(u,u);r=x*x+y*y
    fit=fit_low_order(.2*np.sqrt(3)*(2*r-1),r<=1)
    assert fit['coefficients_waves']['defocus']==pytest.approx(.2)
    assert fit['residual_rms_waves']<1e-12

def test_rectangular_export(tmp_path):
    from optical_studio.signature_exchange import export_responses
    from optical_studio.detector_config import DetectorLayout
    from dataclasses import asdict,replace
    p=reference_telescope('paraboloid');p.metadata['detector_layout']=asdict(DetectorLayout(pitch_x_um=5,pitch_y_um=10))
    r=simulate(p,replace(project_imaging_defaults(p),pupil_samples=33));m=export_responses(r,tmp_path,formats=['npy','h5'])
    a=np.load(tmp_path/'signature_prf_rectangular_pixels.npy');assert a.sum()==pytest.approx(1);assert m['rectangular_prf']['pitch_y_um']==10

def test_imported_mesh_automatic(tmp_path):
    import trimesh
    from optical_studio.model import component
    from dataclasses import replace
    p=reference_telescope('paraboloid');s=replace(project_imaging_defaults(p),pupil_samples=33)
    baseline=simulate(p,s)['metrics']['detector_rays']
    mesh=trimesh.creation.box(extents=[10,10,2]);path=tmp_path/'block.stl';mesh.export(path)
    c=component('cad','Imported test block',(20,0,250));c.cad_file=str(path);p.components.append(c)
    r=simulate(p,s);assert r['metrics']['detector_rays']<baseline
    p.metadata['transparent_component_ids']=[c.id];assert simulate(p,s)['metrics']['detector_rays']==baseline
