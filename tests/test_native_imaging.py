import json
from dataclasses import replace
import numpy as np
import pytest
from scipy.special import j1
import h5py
from optical_studio.native_imaging import (ImagingSettings,reference_telescope,project_imaging_defaults,simulate,
    image_scene,export_result,sweep,_integrate_pixels,simulation_signature)
from optical_studio.model import Project,component,cassegrain_template
from optical_studio.catalog import refractive_index
from optical_studio.assembly import reparent_preserving_world

@pytest.fixture(scope='module')
def ideal():
    p=reference_telescope('paraboloid'); return p,simulate(p,project_imaging_defaults(p))

def test_ideal_paraboloid_geometrical_focus_and_opd(ideal):
    p,r=ideal;m=r['metrics'];assert m['geometric_rms_spot_um']<1e-6
    assert m['wavefront_rms_waves_piston_removed']<1e-6
    assert m['relative_peak_same_pupil']==pytest.approx(1.,abs=1e-9)
    assert m['geometric_pupil_fraction']==1
    assert r['psf'].sum()==pytest.approx(1.);assert r['prf'].sum()==pytest.approx(1.)

def test_ideal_airy_radial_profile(ideal):
    _,r=ideal; psf=r['psf'];mid=len(psf)//2; x=np.arange(12)*r['metrics']['psf_sample_spacing_um']
    # f/10, 0.55 µm, analytical Airy reference at the computed physical sample spacing.
    q=np.pi*x/(.55*10);analytic=np.ones_like(q);analytic[1:]=(2*j1(q[1:])/q[1:])**2
    measured=psf[mid,mid:mid+len(q)]/psf[mid,mid]
    assert np.max(np.abs(measured-analytic))<.035
    assert r['metrics']['encircled_energy_80_radius_um']==pytest.approx(4.94,abs=.6)

def test_mtf_dc_and_circular_aperture_reference(ideal):
    _,r=ideal; f=r['frequency_lp_mm'];mid=len(f)//2; mtf=r['mtf'][mid,mid:];freq=f[mid:];cutoff=1000/(.55*10)
    u=np.clip(freq/cutoff,0,1);reference=2/np.pi*(np.arccos(u)-u*np.sqrt(1-u*u))
    assert mtf[0]==pytest.approx(1.);assert np.max(np.abs(mtf-reference))<.055

def test_analytic_cassegrain_exact_on_axis_focus():
    p=reference_telescope('cassegrain');r=simulate(p,project_imaging_defaults(p));m=r['metrics']
    assert m['geometric_rms_spot_um']<1e-5;assert m['wavefront_rms_waves_piston_removed']<1e-6
    assert m['relative_peak_same_pupil']==pytest.approx(1.,abs=1e-8)
    amplitude=r['pupil_amplitude'];assert amplitude[len(amplitude)//2,len(amplitude)//2]==0

def test_defocus_changes_wavefront_and_spot(ideal):
    p,focused=ideal;r=simulate(p,replace(project_imaging_defaults(p),focus_offset_mm=1.))
    assert r['metrics']['wavefront_rms_waves_piston_removed']>.1
    assert r['metrics']['relative_peak_same_pupil']<.8
    assert r['metrics']['geometric_rms_spot_um']>10

def test_wavelength_scaling(ideal):
    p,r=ideal; red=simulate(p,replace(project_imaging_defaults(p),wavelength_um=1.1))
    assert red['metrics']['psf_sample_spacing_um']==pytest.approx(2*r['metrics']['psf_sample_spacing_um'])
    assert np.allclose(red['psf'],r['psf'],atol=1e-12)

def test_rigid_world_transform_invariance(ideal):
    p,_=ideal; p=reference_telescope('paraboloid');b=project_imaging_defaults(p);r=simulate(p,b)
    group=component('assembly','World group');p.components.append(group)
    for c in p.components[:-1]:reparent_preserving_world(p,c.id,group.id)
    group.position=[-10.,30.,20.];group.rotation=[10.,23.,-15.]
    transformed=simulate(p,b)
    assert transformed['metrics']['geometric_rms_spot_um']<1e-5
    assert np.allclose(transformed['psf'],r['psf'],atol=5e-4)

def test_refractive_lens_and_catalog_index():
    p=Project(name='Refractive paraxial test');ap=component('aperture','Stop',(0,0,-20),diameter=8.)
    lens=component('lens','Plano convex',(0,0,0),diameter=10.,front_radius=100.,back_radius=0.,center_thickness=5.)
    lens.material='Fused silica';n=refractive_index(p.material_library[lens.material],.55)
    det=component('detector','Focal plane',(0,0,5+100/(n-1)-5/n),diameter=20.)
    p.components=[ap,lens,det];p.metadata['optical_sequence']={'component_ids':[c.id for c in p.components],'wavelengths_um':[.55],'field_angles_deg':[[0.,0.]],'stop_component_id':ap.id}
    r=simulate(p,ImagingSettings(launch_sign=1,pupil_samples=33));assert r['metrics']['geometric_rms_spot_um']<5.
    lens.material='Unknown';
    with pytest.raises(ValueError,match='refractive-index'):simulate(p,ImagingSettings(launch_sign=1,pupil_samples=33))

def test_missing_explicit_path_and_bad_direction():
    missing=cassegrain_template();missing.metadata.pop('optical_sequence')
    with pytest.raises(ValueError,match='explicit optical path'):simulate(missing)
    p=reference_telescope('paraboloid')
    with pytest.raises(ValueError,match='Chief reference ray'):simulate(p,replace(project_imaging_defaults(p),launch_sign=1))

def test_pixel_integral_and_local_scene(ideal):
    psf=np.zeros((9,9));psf[4,4]=1.;prf,fraction=_integrate_pixels(psf,.001,2.,5)
    assert prf[2,2]==pytest.approx(1.);assert fraction==pytest.approx(1.)
    _,r=ideal;scene=np.zeros((101,101));scene[50,50]=1
    out=image_scene(scene,r);assert out.sum()==pytest.approx(r['metrics']['prf_crop_energy_fraction']);assert np.all(out>=0)
    with pytest.raises(ValueError):image_scene(np.array([[-1.]]),r)

def test_hdf5_exchange(ideal,tmp_path):
    _,r=ideal;path=export_result(r,tmp_path)
    with h5py.File(path,'r') as f:
        assert f.attrs['format']=='oss-native-optical-signature-v1';assert np.allclose(f['prf'][:],r['prf']);assert f['psf'].attrs['sample_spacing_um']>0
        meta=json.loads(f.attrs['metadata_json']);assert meta['simulation_project_sha256']==r['simulation_project_sha256']
        assert f['rays_world_xyz_mm'].shape[-1]==3

def test_sweep_ledger_and_immutable_nominal(tmp_path):
    p=reference_telescope('paraboloid');sig=simulation_signature(p);base=replace(project_imaging_defaults(p),pupil_samples=33)
    rows=sweep(p,base,tmp_path,wavelengths=[.55,-1.],fields=[[0.,0.]])
    assert [r['status'] for r in rows]==['ok','failed'];assert simulation_signature(p)==sig
    manifest=json.loads((tmp_path/'signature_manifest.json').read_text());assert manifest['processed_cases']==2;assert len(manifest['optical_signatures'])==1
    assert (tmp_path/'sweep_metrics.csv').is_file()
    with pytest.raises(ValueError,match='empty'):sweep(p,base,tmp_path,wavelengths=[.55])
