import json
from pathlib import Path
from dataclasses import replace
import numpy as np
import pytest
from optical_studio.native_imaging import reference_telescope,project_imaging_defaults,simulate,simulation_signature
from optical_studio.signature_exchange import export_responses,load_response,validate_response
from optical_studio.sweep_studio import case_plan,apply_case,run_plan
from optical_studio.geometry_exchange import load_mesh,save_project_bundle,export_mesh_project,import_solid
from optical_studio.model import Project,component

@pytest.fixture(scope='module')
def reference():
    p=reference_telescope('paraboloid');s=replace(project_imaging_defaults(p),pupil_samples=33);return p,s,simulate(p,s)

def test_all_response_formats(reference,tmp_path):
    _,_,r=reference;export_responses(r,tmp_path)
    for key in ('psf','prf'):
        for f in ('signature.h5','signature.npz',f'signature_{key}.npy',f'signature_{key}.csv'):
            a=load_response(tmp_path/f,key);assert np.allclose(a,r[key]);assert a.sum()==pytest.approx(1.)
    for bad in [np.array([-1.]),np.array([[np.nan]]),np.array([[-1.,2.]]),np.zeros((2,2))]:
        with pytest.raises(ValueError):validate_response(bad)

def test_grid_and_oat(reference):
    p,_,_=reference;plan={'axes':[{'path':'settings.wavelength_um','start':.5,'stop':.7,'steps':3},{'path':'settings.field_x_deg','values':[0,.01]}]}
    assert len(case_plan(p,plan))==6;plan['strategy']='one_at_a_time';assert len(case_plan(p,plan))==6;assert case_plan(p,plan)[0]=={}
    plan['axes'][0]['steps']=1000;plan['strategy']='grid'
    with pytest.raises(ValueError):case_plan(p,plan)

def test_pose_and_optical_settings(reference):
    p,s,_=reference;sig=simulation_signature(p);det=p.components[-1];path=f'components.{det.id}.position.z'
    q,b=apply_case(p,s,{path:det.position[2]+.1,'settings.pixel_pitch_um':10.,'settings.prf_pixels':33})
    assert q.components[-1].position[2]==pytest.approx(det.position[2]+.1);assert b.prf_pixels==33;assert b.pixel_pitch_um==10.;assert simulation_signature(p)==sig
    with pytest.raises(ValueError):apply_case(p,s,{'settings.prf_pixels':4.5})

def test_sweep_result_ledger(reference,tmp_path):
    p,s,_=reference;plan={'axes':[{'path':'settings.wavelength_um','values':[.55,-1.]}],'response_formats':['npy']}
    rows=run_plan(p,plan,tmp_path,s);assert [r['status'] for r in rows]==['ok','failed'];assert (tmp_path/'responses/case_0001_prf.npy').is_file();assert (tmp_path/'case_0001_project.json').is_file()
    assert len(json.loads((tmp_path/'signature_manifest.json').read_text())['optical_signatures'])==1

def test_cancelled_sweep(reference,tmp_path):
    p,s,_=reference;rows=run_plan(p,{'axes':[]},tmp_path,s,progress=lambda i,n:False);assert not rows
    assert json.loads((tmp_path/'signature_manifest.json').read_text())['processed_cases']==0

def test_mesh_scene_transform_and_bundle(tmp_path):
    trimesh=pytest.importorskip('trimesh');mesh=trimesh.creation.box(extents=[2.,3.,4.]);scene=trimesh.Scene();scene.add_geometry(mesh,transform=trimesh.transformations.translation_matrix([4,5,6]));path=tmp_path/'geometry.glb';path.write_bytes(scene.export(file_type='glb'))
    v,f=load_mesh(path,2.);assert np.allclose((v.max(0)+v.min(0))/2,[8,10,12]);assert np.allclose(np.ptp(v,axis=0),[4,6,8])
    c=component('cad','Mesh');c.cad_file=str(path);c.metadata['mesh_scale_mm']=2.;p=Project(components=[c]);bundle=save_project_bundle(p,tmp_path/'bundle');assert json.loads(bundle.read_text())['components'][0]['cad_file'].startswith('assets/')
    q=Project.load(bundle);from optical_studio.cad_exchange import tessellate_component
    vv,ff=tessellate_component(q.components[0]);assert np.allclose(np.ptp(vv,axis=0),[4,6,8]);assert Path(q.components[0].cad_file).exists()
    q.components[0].position=[10,0,0];out=export_mesh_project(q,tmp_path/'export.ply');e,_=load_mesh(out);assert np.allclose((e.max(0)+e.min(0))/2,[18,10,12])

def test_brep_import(tmp_path):
    cq=pytest.importorskip('cadquery');p=tmp_path/'box.brep';cq.Workplane('XY').box(2,3,4).val().exportBrep(str(p));shape=import_solid(p);assert shape.Volume()==pytest.approx(24.)
