"""Generic educational telescope templates; no flight qualification."""
from .model import Project, component, cassegrain_template, detailed_cassegrain_template, opir_template
from .native_imaging import reference_telescope, project_imaging_defaults, simulate
from .readiness import suggested_path


def folded_reference():
    """Paraboloid plus two nearly plane folds; not a three-powered-mirror anastigmat."""
    p=Project(name='Native imaging reference — folded three-mirror')
    a=component('aperture','Entrance aperture',(180,0,600),diameter=50.)
    m=component('mirror','Parabolic primary',(0,0,0),diameter=420.,radius=1000.,conic=-1.)
    s=component('mirror','First fold',(108,0,200),diameter=80.,radius=1e12,conic=0.)
    s.rotation=[0.,35.10056182273753,0.]
    t=component('mirror','Second fold',(-42,0,200),diameter=50.,radius=1e12,conic=0.)
    t.rotation=[0.,45.,0.]
    d=component('detector','Focal plane',(-42,0,368.84792613407416),diameter=20.,pixel_pitch_um=5.)
    p.components=[a,m,s,t,d]
    p.metadata['optical_sequence']={'component_ids':[c.id for c in p.components],'wavelengths_um':[.55], 'field_angles_deg':[[0.,0.]],'stop_component_id':a.id}
    p.metadata['native_imaging_defaults']={'launch_sign':-1,'pixel_pitch_um':5.}
    p.metadata['purpose']='Educational folded paraboloid benchmark with near-plane folds. Not an anastigmat; mechanical occultation is not modeled.'
    p.validate();return p


def tma_concept():
    """Editable three-powered-mirror layout, deliberately not a solved prescription."""
    p=folded_reference()
    p.name='Off-axis three-mirror anastigmat concept — unsolved'
    p.components=[]
    c=component('aperture','Entrance aperture',[0.0, 0.0, 600.0], diameter=50.0)
    c.rotation=[0.0, 0.0, 0.0]
    p.components.append(c)
    c=component('mirror','M1 primary',[0.0, 0.0, 0.0], diameter=56, radius=872.6487636041602, conic=-0.8547449606517501)
    c.rotation=[0.0, 7.000000000000001, 0.0]
    p.components.append(c)
    c=component('mirror','M2 secondary',[52.76909582987138, 0.0, 211.64528343437397], diameter=48, radius=728.4744445096028, conic=-2.770035152318977)
    c.rotation=[0.0, -0.8934893887043085, 0.0]
    p.components.append(c)
    c=component('mirror','M3 tertiary',[115.33048517472591, 0.0, -9.633913467955267], diameter=48, radius=695.6440862242721, conic=0.7657248000810707)
    c.rotation=[0.0, -2.8920703770028995, 0.0]
    p.components.append(c)
    c=component('detector','Focal plane',[144.00705292967925, 0.0, 152.95189070427537], diameter=20.0, pixel_pitch_um=5.0)
    c.rotation=[0.0, 10.00283802340282, 0.0]
    p.components.append(c)
    p.metadata['optical_sequence']['component_ids']=[c.id for c in p.components]
    p.metadata['optical_sequence']['stop_component_id']=p.components[0].id
    p.metadata['warning']='Geometrically fitted starting prescription, not an anastigmatic solution. Evaluate field aberrations before use.'
    p.metadata['purpose']=p.metadata['warning']
    p.validate();return p


def detailed_reference():
    p=detailed_cassegrain_template(); ref=reference_telescope('cassegrain')
    p.name='Native imaging reference — Cassegrain with mechanics'
    lookup={c.name:c for c in p.components}
    names=['Entrance aperture','Primary mirror','Secondary mirror','Image-plane placeholder']
    optical=[lookup[n] for n in names]
    for c,r in zip(optical,ref.components):
        c.params.update(r.params);c.position=list(r.position);c.rotation=list(r.rotation)
    optical[-1].name='Final focal plane'
    p.metadata['optical_sequence']={**ref.metadata['optical_sequence'],'component_ids':[c.id for c in optical],'stop_component_id':optical[0].id}
    p.metadata['native_imaging_defaults']=ref.metadata['native_imaging_defaults']
    p.metadata['warning']='Analytic on-axis optical prescription; supported mechanical volumes block rays; no structural or flight qualification.'
    p.validate();return p


from .tma_mechanics import build_tma, VARIANTS


def tma_enclosed():
    return build_tma('tma_enclosed')


def tma_compact():
    return build_tma('tma_compact')


def tma_baffled():
    return build_tma('tma_baffled')


def tma_spider():
    return build_tma('tma_spider')


def audit_templates():
    """Audit nominal cases only, using explicit suggested order on temporary concepts."""
    from dataclasses import replace
    cases=[cassegrain_template,detailed_cassegrain_template,opir_template,lambda:reference_telescope('paraboloid'),lambda:reference_telescope('cassegrain'),detailed_reference,folded_reference,tma_concept,tma_enclosed,tma_compact,tma_baffled,tma_spider]
    rows=[]
    for factory in cases:
        p=factory(); suggested='optical_sequence' not in p.metadata
        if suggested:
            p.metadata['optical_sequence']={'component_ids':suggested_path(p),'wavelengths_um':[.55],'field_angles_deg':[[0.,0.]],'stop_component_id':None}
        row={'template':p.name,'path':'suggested (audit copy)' if suggested else 'saved'}
        try:
            r=simulate(p,replace(project_imaging_defaults(p),pupil_samples=33,fft_padding=4))
            row.update(wavelength_um=project_imaging_defaults(p).wavelength_um, pupil_samples=33, detector_clear_fraction=r['metrics']['geometric_detector_clear_fraction'], stages=r['stages'], qualification='nominal on-axis reference' if r['metrics']['geometric_rms_spot_um']<.01 and r['metrics']['wavefront_rms_waves_piston_removed']<.001 and r['metrics']['geometric_detector_clear_fraction']>=.999 else 'traceable; not qualified',status='computed',rms_spot_um=r['metrics']['geometric_rms_spot_um'],wavefront_rms_waves=r['metrics']['wavefront_rms_waves_piston_removed'],surviving_rays=r['metrics']['detector_rays'],warnings=r['warnings'])
        except Exception as e:row.update(status='failed',error=str(e))
        rows.append(row)
    return rows

if __name__=='__main__':
    import json
    print(json.dumps(audit_templates(),indent=2))
