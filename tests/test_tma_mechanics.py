from dataclasses import replace
from pathlib import Path
import pytest
from optical_studio import template_library as library
from optical_studio.model import Project
from optical_studio.geometry import preview_surfaces
from optical_studio.assembly import world_matrix
from optical_studio.native_imaging import simulate, project_imaging_defaults


@pytest.mark.parametrize('key,blocked', [('tma_enclosed',0),('tma_compact',0),
                                        ('tma_baffled',176),('tma_spider',89)])
def test_package(key, blocked):
    project = getattr(library,key)()
    example = Project.load(Path(__file__).resolve().parents[1]/'examples'/(key+'.json'))
    assert [(c.kind,c.params,c.position,c.rotation) for c in project.components] == [
        (c.kind,c.params,c.position,c.rotation) for c in example.components]
    for c in project.components:
        assert preview_surfaces(c,world_transform=world_matrix(project,c.id))
    for field in [(0.,0.),(.2,0.),(-.2,0.),(0.,.2),(0.,-.2)]:
        settings=replace(project_imaging_defaults(example),field_xy_deg=field,pupil_samples=33)
        result=simulate(example,settings)
        assert result['metrics']['geometric_detector_clear_fraction']==1
        assert not any(s['mirror_blocked'] for s in result['stages'])
        losses=sum(s['mechanical_blocked'] for s in result['stages'])
        assert result['metrics']['detector_rays']==result['stages'][0]['survivors']-losses
        if field==(0.,0.):
            assert losses==blocked
            assert bool(result['blocked_rays'])==bool(blocked)
