from dataclasses import replace
from copy import deepcopy
import pytest
from optical_studio.readiness import check_path,chief_preflight,suggested_path
from optical_studio.model import cassegrain_template
from optical_studio.native_imaging import reference_telescope,project_imaging_defaults


def test_concept_requires_explicit_path_and_suggestion_does_not_edit():
    p=cassegrain_template();p.metadata.pop("optical_sequence");before=deepcopy(p.metadata)
    ok,reason=check_path(p);assert not ok and 'No explicit' in reason
    ids=suggested_path(p);lookup={c.id:c for c in p.components}
    assert lookup[ids[0]].kind=='aperture' and lookup[ids[-1]].kind=='detector'
    assert p.metadata==before

@pytest.mark.parametrize('kind',['cassegrain','paraboloid'])
def test_reference_path_and_chief_preflight(kind):
    p=reference_telescope(kind);before=deepcopy(p.metadata)
    assert check_path(p)[0]
    labels=chief_preflight(p,project_imaging_defaults(p))
    assert labels and 'detector' in labels[-1].lower()
    assert p.metadata==before


def test_wrong_order_disabled_and_missing_detector():
    p=reference_telescope('cassegrain');seq=deepcopy(p.metadata['optical_sequence'])
    seq['component_ids'].reverse();assert not check_path(p,seq)[0]
    p.components[1].enabled=False;assert not check_path(p)[0]
    p.components[1].enabled=True
    p.metadata['optical_sequence']['component_ids'].pop();assert not check_path(p)[0]
    with pytest.raises(ValueError,match='detector'):chief_preflight(p,project_imaging_defaults(p))


def test_chief_preflight_reports_invalid_launch_direction():
    p=reference_telescope('cassegrain');s=project_imaging_defaults(p)
    with pytest.raises(ValueError,match='Chief reference ray'):chief_preflight(p,replace(s,launch_sign=-s.launch_sign))


def test_saved_native_result_round_trip(tmp_path):
    from optical_studio.saved_results import load_saved_result
    from optical_studio.native_imaging import simulate,export_result
    import numpy as np
    p=reference_telescope('paraboloid');s=replace(project_imaging_defaults(p),pupil_samples=33)
    r=simulate(p,s);path=export_result(r,tmp_path);loaded=load_saved_result(path)
    assert np.array_equal(loaded['psf'],r['psf'])
    assert np.array_equal(loaded['prf'],r['prf'])
    assert loaded['metrics']==r['metrics']


def test_concept_suggested_order_is_not_world_z_order():
    p=cassegrain_template();p.metadata.pop("optical_sequence")
    lookup={c.id:c.name for c in p.components}
    assert [lookup[i] for i in suggested_path(p)]==['Entrance aperture','Primary mirror','Secondary mirror','Image-plane placeholder']
    assert p.components[0].params['radius']==650
    assert 'optical_sequence' not in p.metadata


def test_failure_reports_last_reached_surface():
    p=reference_telescope('cassegrain');s=project_imaging_defaults(p)
    with pytest.raises(ValueError,match='Last reached:'):
        chief_preflight(p,replace(s,launch_sign=-s.launch_sign))
