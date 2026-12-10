import json
import numpy as np
import pytest
from optical_studio.coating_optics import film_response, bulk_transmission, complex_index, import_rii_yaml, spectral_study, export_study

@pytest.mark.parametrize('pol',['s','p'])
def test_fresnel_and_quarter_wave(pol):
    bare=film_response(.55,0,1,1.5,[],pol)
    assert bare['R']==pytest.approx(.04)
    assert bare['T']==pytest.approx(.96)
    n=np.sqrt(1.5)
    ar=film_response(.55,0,1,1.5,[(n,550/(4*n))],pol)
    assert ar['R']<1e-25
    assert ar['T']==pytest.approx(1)

def test_brewster_and_tir():
    assert film_response(.55,np.degrees(np.arctan(1.5)),1,1.5,[],'p')['R']<1e-25
    assert film_response(.55,60,1.5,1,[],'s')['R']==pytest.approx(1)

def test_absorbing_film_and_stability():
    for pol in ('s','p'):
        v=film_response(.55,45,1,1.5,[(.7+7j,100000)],pol)
        assert v['T']==0
        assert v['R']+v['T']+v['A']==pytest.approx(1)
        assert v['A']>0

def test_bulk():
    assert bulk_transmission(.001,1,1)==pytest.approx(np.exp(-4*np.pi))
    with pytest.raises(ValueError):bulk_transmission(-1,1,1)

def test_yaml_and_study(tmp_path):
    f=tmp_path/'test.yml';f.write_text('REFERENCES: Synthetic test fixture\nDATA:\n- type: tabulated nk\n  data: |\n    0.5 1.5 0\n    0.7 1.5 0\n')
    rec=import_rii_yaml(f);assert complex_index(rec,.6)==1.5
    with pytest.raises(ValueError):complex_index(rec,.8)
    stack={'source':'synthetic test','substrate':'glass','layers':[]};lib={'glass':rec}
    rows=spectral_study(stack,lib,[.5,.6],[0,20],[.9,1.1]);assert len(rows)==16
    export_study(tmp_path,stack,lib,rows);assert len(json.loads((tmp_path/'coating_study.json').read_text())['dataset_sha256']['glass'])==64

def test_unknown_extinction():
    r={'refractive_index_samples':[{'wavelength_um':.55,'n':1.5}]}
    with pytest.raises(ValueError):complex_index(r,.55)
    r['assume_lossless']=True;assert complex_index(r,.55)==1.5
