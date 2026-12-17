import pytest
from dataclasses import replace
from optical_studio.template_library import detailed_reference, folded_reference, tma_concept
from optical_studio.native_imaging import simulate, project_imaging_defaults
from optical_studio.geometry import preview_surfaces
from optical_studio.assembly import world_matrix
from optical_studio.viewport_navigation import zoom_factor

@pytest.mark.parametrize('factory',[detailed_reference,folded_reference])
def test_new_reference_focus(factory):
    p=factory();r=simulate(p,replace(project_imaging_defaults(p),pupil_samples=33))
    assert r['metrics']['geometric_rms_spot_um']<.01
    assert r['metrics']['wavefront_rms_waves_piston_removed']<.001
    assert r['metrics']['detector_rays']>25

def test_tma_concept_renderable_and_not_qualified():
    p=tma_concept();assert 'unsolved' in p.name and 'not an anastigmatic solution' in p.metadata['warning']
    assert len([c for c in p.components if c.kind=='mirror'])==3
    for c in p.components:assert preview_surfaces(c,world_transform=world_matrix(p,c.id))

def test_zoom():
    assert zoom_factor(1,1.25)==1.25
    assert zoom_factor(1.25,.8)==1
    assert zoom_factor(1,100)==50
    assert zoom_factor(1,.001)==.1
    with pytest.raises(ValueError):zoom_factor(1,0)

from optical_studio.model import cassegrain_template, detailed_cassegrain_template, opir_template
from optical_studio.readiness import suggested_path

@pytest.mark.parametrize('factory',[cassegrain_template,detailed_cassegrain_template,opir_template])
def test_corrected_templates_default_imaging(factory):
    p=factory(); s=project_imaging_defaults(p)
    r=simulate(p,s); m=r['metrics']
    assert m['geometric_rms_spot_um']<.01
    assert m['wavefront_rms_waves_piston_removed']<.001
    assert m['geometric_detector_clear_fraction']==1
    assert m['detector_rays']>25
    assert suggested_path(p)==p.metadata['optical_sequence']['component_ids']


def test_wheel_does_not_zoom(monkeypatch):
    pytest.importorskip('PySide6')
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    from PySide6.QtWidgets import QApplication
    from optical_studio.gui import Viewer
    app=QApplication.instance() or QApplication([])
    v=Viewer()
    class Event:
        accepted=False
        def accept(self):self.accepted=True
    e=Event();v.wheelEvent(e)
    assert e.accepted and v._zoom_factor==1
    v.zoom(1.25);assert v._zoom_factor==1.25
    v.close()

@pytest.mark.parametrize('field',[(0.,0.),(.2,0.),(-.2,0.),(0.,.2),(0.,-.2)])
def test_tma_field_clearance(field):
    p=tma_concept()
    result=simulate(p,replace(project_imaging_defaults(p),field_xy_deg=field,pupil_samples=33))
    assert result['stages'][0]['survivors']==(797 if field==(0.,0.) else 795)
    assert result['metrics']['detector_rays']==result['stages'][0]['survivors']
    assert result['metrics']['geometric_detector_clear_fraction']==1
    assert result['metrics']['geometric_rms_spot_um']<50
    assert all(stage['mirror_blocked']==0 for stage in result['stages'])

def test_unexpected_fold_blocks_input():
    p=folded_reference()
    p.components[2].position[0]=180.
    with pytest.raises(ValueError,match='Mirror crossing: First fold'):
        simulate(p,replace(project_imaging_defaults(p),pupil_samples=33))
