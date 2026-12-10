import numpy as np
import pytest
from dataclasses import replace
from optical_studio.obstructions import ring_hit,box_hit
from optical_studio.field_batch import parse_fields,run_fields
from optical_studio.native_imaging import reference_telescope,simulate,project_imaging_defaults
from optical_studio.model import component

def test_ring_and_box():
    p=np.array([[0,0,3],[1.5,0,3],[3,0,3]],float);d=np.tile([0.,0.,-1.],(3,1));t=np.full(3,6.)
    assert ring_hit(p,d,t,1,2,-1,1).tolist()==[False,True,False]
    assert box_hit(p,d,t,[-1,-1,-1],[1,1,1]).tolist()==[True,False,False]
    assert not ring_hit(p,d,np.ones(3),1,2,-1,1).any()

def test_field_parser():
    assert parse_fields('0,0; .01, -0.02')==[[0,0],[.01,-.02]]
    for bad in ('0,0;', '0', 'nan,0','30,0'):
        with pytest.raises(ValueError):parse_fields(bad)

def test_automatic_obstruction():
    p=reference_telescope('paraboloid');s=replace(project_imaging_defaults(p),pupil_samples=33)
    baseline=simulate(p,s);c=component('housing','Test stop',(0,0,250),outer_diameter=60,inner_diameter=40,length=5)
    p.components.append(c);r=simulate(p,s)
    p.metadata['transparent_component_ids']=[c.id];assert simulate(p,s)['metrics']['detector_rays']==baseline['metrics']['detector_rays']
    assert r['metrics']['detector_rays']<baseline['metrics']['detector_rays']
    assert sum(x.get('mechanical_blocked',0) for x in r['stages'])>0

def test_batch(tmp_path):
    p=reference_telescope('paraboloid');rows=run_fields(p,[[0,0],[.01,0]],[.55],tmp_path)
    assert len(rows)==2 and all(r['status']=='ok' for r in rows)
    assert (tmp_path/'sweep_metrics.csv').exists()

def test_rectangular_sensor():
    from optical_studio.sensor_preview import accumulate_psf
    from optical_studio.detector_config import DetectorLayout
    layout=DetectorLayout(columns=8,rows=5,pitch_x_um=10,pitch_y_um=20)
    sensor=np.zeros((5,8));psf=np.ones((3,3))/9
    assert accumulate_psf(sensor,layout,psf,.005,(0,0))==pytest.approx(1)
    assert sensor.sum()==pytest.approx(1)
    assert accumulate_psf(sensor,layout,psf,.005,(100,0))==0
