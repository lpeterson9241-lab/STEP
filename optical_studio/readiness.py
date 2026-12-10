"""Structural readiness and optional chief-ray preflight (not validation of imaging accuracy)."""
from .sequential import validate_sequence, default_sequence


def suggested_path(project):
    """Conservative authoring suggestion only; never used by the solver automatically."""
    lookup={c.id:c for c in project.components}
    ids=default_sequence(project)
    # Bundled illustrative Cassegrain: intended traversal, not a solved prescription.
    if project.name in ('Cassegrain concept — illustrative', 'Cassegrain optomechanical concept — illustrative'):
        names={c.name:c.id for c in project.components if c.enabled}
        order=('Entrance aperture','Primary mirror','Secondary mirror','Image-plane placeholder')
        if all(n in names for n in order) and set(ids)=={names[n] for n in order}:
            return [names[n] for n in order]
    if project.name == 'OPIR infrared payload — conceptual':
        names={c.name:c.id for c in project.components if c.enabled}
        order=('Entrance aperture','Primary IR mirror','Secondary IR mirror','Infrared focal plane')
        if all(n in names for n in order) and set(ids)=={names[n] for n in order}:
            return [names[n] for n in order]
    return ([i for i in ids if lookup[i].kind=='aperture'] +
            [i for i in ids if lookup[i].kind not in ('aperture','detector')] +
            [i for i in ids if lookup[i].kind=='detector'])


def check_path(project, sequence=None):
    seq=project.metadata.get('optical_sequence') if sequence is None else sequence
    if not seq:return False,'No explicit optical path saved. Select and order the optical components.'
    try:
        validate_sequence(project,seq)
        lookup={c.id:c for c in project.components}; comps=[lookup[i] for i in seq['component_ids']]
        if any(not c.enabled for c in comps):raise ValueError('Remove disabled elements from the optical path.')
        if len(comps)<2 or comps[-1].kind!='detector' or any(c.kind=='detector' for c in comps[:-1]):
            raise ValueError('The optical path must end at exactly one detector.')
        if not any(c.kind in ('mirror','lens') for c in comps):raise ValueError('Include at least one focusing mirror or lens.')
        return True,'Explicit optical path defined; not yet proof of correct focus or diffraction accuracy.'
    except (ValueError,TypeError,KeyError) as exc:return False,str(exc)


def chief_preflight(project, settings):
    from .native_imaging import _compile
    ok,reason=check_path(project)
    if not ok:raise ValueError(reason)
    surfaces,*_= _compile(project,settings)
    return [s.label for s in surfaces]
