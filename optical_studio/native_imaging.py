"""Native, sequential research optics. Millimetres, vacuum outside solid lenses.

Analytic conic/asphere intersections in the project world frame; scalar,
near-focus Fourier diffraction from a ray-sampled exit plane. NOT a general
non-sequential, stray-light, polarization, or calibrated radiometry solver.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict, replace
from pathlib import Path
import math, json, csv, hashlib
import numpy as np
from scipy.spatial import cKDTree
from scipy.interpolate import LinearNDInterpolator
from scipy.signal import fftconvolve
from .assembly import world_matrix
from .model import Project, component
from .optical_surfaces import ORDERS, asphere_sag
from .catalog import refractive_index
from .sequential import validate_sequence
from .results_exchange import geometry_signature

ENGINE = 'native-sequential-scalar-v1'


def simulation_signature(project):
    # Include temperature/profile metadata omitted by the legacy geometry fingerprint.
    return hashlib.sha256(json.dumps(project.to_dict(),sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')).hexdigest()

@dataclass(frozen=True)
class ImagingSettings:
    wavelength_um: float = 0.55
    field_xy_deg: tuple[float, float] = (0., 0.)
    pupil_samples: int = 65
    fft_padding: int = 4
    pixel_pitch_um: float = 5.
    prf_pixels: int = 65
    launch_sign: int = -1  # direction relative to first component local Z
    entrance_diameter_mm: float | None = None
    entrance_obscuration_mm: float = 0.
    focus_offset_mm: float = 0.  # detector LOCAL Z, not an auto-focus
    allow_ideal_filter: bool = False
    max_ray_overlays: int = 60

    def validate(self):
        scalars = [self.wavelength_um, self.pixel_pitch_um, self.entrance_obscuration_mm,
                   self.focus_offset_mm, *self.field_xy_deg]
        if self.entrance_diameter_mm is not None: scalars.append(self.entrance_diameter_mm)
        if not all(math.isfinite(v) for v in scalars): raise ValueError('Nonfinite imaging setting')
        if len(self.field_xy_deg)!=2 or any(abs(v)>=30 for v in self.field_xy_deg):
            raise ValueError('Field angles must be a pair within ±30 degrees in entrance-local axes')
        if self.wavelength_um<=0 or self.pixel_pitch_um<=0: raise ValueError('Positive wavelength and pixel pitch required')
        if self.launch_sign not in (-1,1): raise ValueError('Launch sign must be -1 or +1')
        if not isinstance(self.pupil_samples,int) or not 17<=self.pupil_samples<=257 or self.pupil_samples%2!=1:
            raise ValueError('Pupil samples must be an odd integer from 17 through 257')
        if not isinstance(self.fft_padding,int) or not 2<=self.fft_padding<=8:
            raise ValueError('FFT padding must be 2–8')
        if not isinstance(self.prf_pixels,int) or not 3<=self.prf_pixels<=257 or self.prf_pixels%2!=1:
            raise ValueError('PRF size must be odd, 3–257')
        if self.entrance_obscuration_mm<0 or (self.entrance_diameter_mm is not None and self.entrance_diameter_mm<=0):
            raise ValueError('Invalid entrance pupil diameter or obscuration')
        if not isinstance(self.max_ray_overlays,int) or not 0<=self.max_ray_overlays<=200:
            raise ValueError('Ray overlay count must be 0–200')

@dataclass
class Surface:
    label: str
    cid: str
    transform: np.ndarray
    radius: float
    conic: float
    coefficients: dict
    diameter: float
    hole: float
    interaction: str
    n_after: float = 1.


def _unit(a):
    return a / np.linalg.norm(a, axis=-1, keepdims=True)


def _sag_derivative(s, r):
    c=0. if s.radius==0 else 1./s.radius
    q=1-(1+s.conic)*(c*r)**2
    valid=q>=0
    root=np.sqrt(np.maximum(q,1e-20))
    z=c*r*r/(1+root)
    slope=c*r/root
    for order,a in s.coefficients.items():
        z+=a*r**order; slope+=order*a*r**(order-1)
    return z,slope,valid


def intersect(surface, origins, directions):
    """Forward root near the surface vertex; returns distance, local hit/normal, convergence."""
    R=surface.transform[:3,:3]; v=surface.transform[:3,3]
    p=(origins-v)@R; d=directions@R
    good=np.abs(d[:,2])>1e-10
    t=np.divide(-p[:,2],d[:,2],out=np.zeros(len(p)),where=good)
    for _ in range(35):
        q=p+t[:,None]*d
        r=np.hypot(q[:,0],q[:,1]); z,slope,valid=_sag_derivative(surface,r)
        radial=np.divide(q[:,:2],r[:,None],out=np.zeros_like(q[:,:2]),where=r[:,None]>1e-14)
        f=q[:,2]-z
        df=d[:,2]-slope*np.sum(radial*d[:,:2],axis=1)
        step=np.divide(f,df,out=np.zeros_like(f),where=np.abs(df)>1e-14)
        step=np.clip(step,-max(surface.diameter,1.),max(surface.diameter,1.))
        t-=step
        if np.max(np.abs(step),initial=0)<1e-10: break
    q=p+t[:,None]*d; r=np.hypot(q[:,0],q[:,1]); z,slope,valid=_sag_derivative(surface,r)
    radial=np.divide(q[:,:2],r[:,None],out=np.zeros_like(q[:,:2]),where=r[:,None]>1e-14)
    norm=_unit(np.column_stack((-slope[:,None]*radial,np.ones(len(r)))))
    good &= valid & (t>1e-8) & np.isfinite(t) & (np.abs(q[:,2]-z)<1e-7)
    return t,q,norm@R.T,good


def _surface(c, w, side, interaction, n_after=1.):
    p=c.params; mat=w.copy(); offset=0.
    if c.kind=='mirror':
        radius=p['radius']; k=p.get('conic',0); coeff={i:p.get(f'a{i}',0.) for i in ORDERS}
    elif c.kind=='lens':
        radius=p[f'{side}_radius']; k=p.get(f'{side}_conic',0); coeff={i:p.get(f'{side}_a{i}',0.) for i in ORDERS}
        if side=='back': offset=p['center_thickness']
    else: radius=k=0.; coeff={}
    mat[:3,3]+=mat[:3,2]*offset
    return Surface(c.name+' / '+side,c.id,mat,float(radius),float(k),coeff,float(p['diameter']),float(p.get('hole_diameter',0)),interaction,float(n_after))


def _advance(s,p,d,opl,n,alive,clip=True):
    # Only live rays enter the solver; failed coordinates never enter later calculations.
    idx=np.flatnonzero(alive)
    if not len(idx): return np.zeros(0,dtype=int),n,{'miss':0,'aperture':0,'tir':0}
    t,q,normal,ok=intersect(s,p[idx],d[idx]); miss=int((~ok).sum())
    r=np.hypot(q[:,0],q[:,1]); inside=(r<=s.diameter/2+1e-8)&(r>=s.hole/2-1e-8)
    clipped=int((ok&~inside).sum()) if clip else 0
    if clip: ok &= inside
    hit=idx[ok]; normal=normal[ok]; newd=d[hit].copy(); tir=0
    opl[hit]+=n*t[ok]; p[hit]+=t[ok,None]*newd
    if s.interaction=='reflect':
        newd-=2*np.sum(newd*normal,axis=1)[:,None]*normal
    elif s.interaction=='refract':
        cosine=-np.sum(newd*normal,axis=1)
        flip=cosine<0; normal[flip]*=-1; cosine=np.abs(cosine)
        eta=n/s.n_after; discriminant=1-eta*eta*(1-cosine*cosine)
        good=discriminant>=0; tir=int((~good).sum())
        newd=eta*newd+(eta*cosine-np.sqrt(np.maximum(0,discriminant)))[:,None]*normal
        hit=hit[good]; newd=newd[good]; n=s.n_after
    d[hit]=_unit(newd)
    alive[:]=False; alive[hit]=True
    return hit,n,{'miss':miss,'aperture':clipped,'tir':tir}


def _lens_index(project,c,wavelength):
    record=project.material_library.get(c.material,{})
    if 'operating_temperature_K' in c.metadata:
        from .thermo_optics import conditioned_index
        return conditioned_index(record,wavelength,c.metadata['operating_temperature_K'])['n']
    return refractive_index(record,wavelength)


def _compile(project, settings):
    """Resolve the author-defined traversal and launch geometry. Never use world-Z sort."""
    project.validate(); settings.validate()
    seq=project.metadata.get('optical_sequence')
    if not seq: raise ValueError('Define an explicit optical path in Properties → Optical path and wavelengths. The conceptual CAD templates are not solved prescriptions.')
    validate_sequence(project,seq); lookup={c.id:c for c in project.components}
    comps=[lookup[i] for i in seq['component_ids']]
    if any(not c.enabled for c in comps): raise ValueError('Disabled element in explicit optical path')
    if len(comps)<2 or comps[-1].kind!='detector' or any(c.kind=='detector' for c in comps[:-1]):
        raise ValueError('Path must contain optical elements and end at exactly one detector')
    if not any(c.kind in ('lens','mirror') for c in comps): raise ValueError('A focusing mirror or lens is required')
    if any(c.kind=='filter' for c in comps) and not settings.allow_ideal_filter:
        raise ValueError('Filter model is not a physical plate. Explicitly permit ideal thin aperture approximation or omit it.')
    first=comps[0]; frame=world_matrix(project,first.id); R=frame[:3,:3]
    D=float(settings.entrance_diameter_mm or first.params['diameter'])
    if settings.entrance_obscuration_mm>=D: raise ValueError('Entrance obscuration must be smaller than entrance diameter')
    ax,ay=np.radians(settings.field_xy_deg); direction=_unit(R@np.array([np.tan(ax),np.tan(ay),settings.launch_sign]))
    sag_extent=0.
    if first.kind in ('mirror','lens'):
        from .optical_surfaces import component_sag
        r=np.linspace(0,first.params['diameter']/2,129)
        if first.kind=='mirror': sag_extent=float(np.max(np.abs(component_sag(first,r))))
        else: sag_extent=float(max(np.max(np.abs(component_sag(first,r,'front'))),np.max(np.abs(first.params['center_thickness']+component_sag(first,r,'back')))))
    distance=(sag_extent+1.)/max(.2,abs(direction@R[:,2])); launch=frame[:3,3]-direction*distance
    # Entrance basis perpendicular to wave direction; no arbitrary optical phase ramp.
    ex=_unit(R[:,0]-direction*np.dot(R[:,0],direction)); ey=_unit(R[:,1]-direction*np.dot(R[:,1],direction)-ex*np.dot(R[:,1],ex))
    surfaces=[]; cp=launch[None,:].copy(); cd=direction[None,:].copy(); op=np.zeros(1); live=np.ones(1,dtype=bool); n=1.
    for c in comps:
        w=world_matrix(project,c.id)
        if c.kind=='lens':
            if not live[0]: raise ValueError('Chief reference ray missed before lens; cannot establish lens traversal')
            index=_lens_index(project,c,settings.wavelength_um)
            if cd[0]@w[:3,2]>0: order=('front','back')
            else: order=('back','front')
            items=[_surface(c,w,order[0],'refract',index),_surface(c,w,order[1],'refract',1.)]
        elif c.kind=='mirror': items=[_surface(c,w,'reflective_face','reflect')]
        else:
            if c.kind=='detector': w[:3,3]+=w[:3,2]*settings.focus_offset_mm
            items=[_surface(c,w,c.kind,'detector' if c.kind=='detector' else 'pass')]
        for s in items:
            surfaces.append(s)
            # Reference chief is mathematical: aperture obscuration is deliberately ignored.
            _,n,_=_advance(s,cp,cd,op,n,live,clip=False)
            if not live[0]:
                previous=surfaces[-2].label if len(surfaces)>1 else 'launch plane'
                raise ValueError(f'Chief reference ray cannot reach {s.label}. Last reached: {previous}.\n'
                    f'Check explicit traversal, incident direction and actual surface positions. '
                    f'A geometric path alone does not establish a focused optical prescription.')
    return surfaces,launch,direction,ex,ey,D,cp[0],cd[0]


def _integrate_pixels(psf, dx_mm, pitch_um, count):
    """Flux-conserving overlap of piecewise-constant sample cells and detector pixels."""
    pitch=pitch_um*1e-3; n=psf.shape[0]
    x=(np.arange(n)-n//2)*dx_mm; centers=(np.arange(count)-count//2)*pitch
    overlap=np.maximum(0.,np.minimum(centers[:,None]+pitch/2,x[None,:]+dx_mm/2)-np.maximum(centers[:,None]-pitch/2,x[None,:]-dx_mm/2))/dx_mm
    prf=overlap@psf@overlap.T; fraction=float(prf.sum())
    if fraction<=0: raise ValueError('No PSF energy in requested PRF crop')
    return prf/fraction,fraction


def _metrics(psf,dx,reference):
    n=psf.shape[0]; xy=(np.arange(n)-n//2)*dx; xx,yy=np.meshgrid(xy,xy)
    cx=float(np.sum(xx*psf)); cy=float(np.sum(yy*psf))
    rr=np.hypot(xx-cx,yy-cy); order=np.argsort(rr.ravel()); cumulative=np.cumsum(psf.ravel()[order]); radii=rr.ravel()[order]
    mtf=np.abs(np.fft.fftshift(np.fft.fft2(np.fft.ifftshift(psf)))); mtf/=mtf[n//2,n//2]
    freq=np.fft.fftshift(np.fft.fftfreq(n,dx))
    return {'psf_centroid_xy_mm':[cx,cy], 'encircled_energy_50_radius_um':float(np.interp(.5,cumulative,radii)*1000),
            'encircled_energy_80_radius_um':float(np.interp(.8,cumulative,radii)*1000),
            'relative_peak_same_pupil':float(psf.max()/reference.max())},mtf,freq


def simulate(project:Project, settings:ImagingSettings=ImagingSettings(), *, capture=None):
    """Trace a plane wave and calculate a scalar near-focus PSF plus pixel PRF.

    Supported mechanical geometry blocks finite ray segments by default.
    No absolute throughput or radiometry.
    """
    surfaces,launch,direction,ex,ey,D,chief,chief_dir=_compile(project,settings)
    N=settings.pupil_samples; spacing=D/(N-1); axis=np.linspace(-D/2,D/2,N); X,Y=np.meshgrid(axis,axis)
    r=np.hypot(X,Y); mask=(r<=D/2+1e-10)&(r>=settings.entrance_obscuration_mm/2-1e-10)
    p=launch+X.ravel()[:,None]*ex+Y.ravel()[:,None]*ey; d=np.repeat(direction[None,:],len(p),axis=0); opl=np.zeros(len(p)); alive=mask.ravel().copy()
    from .obstructions import compile_obstructions, blocked_segments
    mechanics=list(compile_obstructions(project))
    mirrors=[face for face in surfaces if face.interaction=='reflect']
    check_faces=project.metadata.get('check_mirror_crossings',len(mirrors)>=3)
    launched=int(alive.sum()); n=1.; history=[p.copy()]; blocked_rays={}; stages=[]; last_p=last_d=last_op=None
    for s in surfaces:
        if s.interaction=='detector': last_p=p.copy();last_d=d.copy();last_op=opl.copy()
        objects=mechanics.copy()
        if check_faces:
            objects.extend((None,None,face) for face in mirrors if face.cid!=s.cid)
        losses={}
        if objects:
            idx=np.flatnonzero(alive); t,_,_,ok=intersect(s,p[idx],d[idx]); ids=idx[ok]
            blocked,losses=blocked_segments(objects,p[ids],d[ids],t[ok])
            # Keep a bounded, spatially distributed sample of terminated paths.
            bi=np.flatnonzero(blocked)
            budget=max(0,settings.max_ray_overlays-len(blocked_rays))
            if len(bi) and budget:
                from .obstructions import first_block_distance
                bi=bi[np.linspace(0,len(bi)-1,min(budget,len(bi)),dtype=int)]
                ii=ids[bi]; distances=first_block_distance(objects,p[ii],d[ii],t[ok][bi])
                for j,dist in zip(ii,distances):
                    blocked_rays['blocked_'+str(j)]=np.vstack([*[h[j] for h in history],p[j]+dist*d[j]])
            alive[ids[blocked]]=False
        hits,n,counts=_advance(s,p,d,opl,n,alive,clip=s.interaction!='detector')
        if objects:
            crossings={k:v for k,v in losses.items() if k.startswith('Mirror crossing: ')}
            mechanical={k:v for k,v in losses.items() if k not in crossings}
            counts.update(mechanical_blocked=sum(mechanical.values()),mechanical_by_component=mechanical,
                          mirror_blocked=sum(crossings.values()),mirror_by_surface=crossings)
        history.append(p.copy()); stages.append({'surface':s.label,'survivors':int(len(hits)),**counts})
        if not len(hits): raise ValueError(f'No rays survive {s.label}; check optical prescription, aperture and signed positions. Surface losses: intersection misses={counts["miss"]}, aperture clips={counts["aperture"]}, total internal reflection={counts["tir"]}. Unexpected mirror hits={counts.get("mirror_by_surface",{})}. Mechanical blocks={counts.get("mechanical_blocked",0)}. Previous surface: {stages[-2]["surface"] if len(stages)>1 else "launch"}.')
    if n!=1.: raise ValueError('Detector must be in vacuum; embedded detectors unsupported')
    good=alive.copy(); valid=np.flatnonzero(good)
    if len(valid)<25: raise ValueError('Too few surviving pupil samples for diffraction')
    det=surfaces[-1].transform; R=det[:3,:3]; normal=R[:,2].copy()
    if normal@chief_dir<0: normal=-normal
    angle=np.degrees(np.arccos(np.clip(normal@chief_dir,-1,1)))
    if angle>12: raise ValueError('Detector chief-ray incidence exceeds 12°: near-focus scalar model not applicable')
    # The exit plane is parallel to the detector, just downstream of all last-surface hits.
    q=last_p[good]; k=last_d[good]; projection=(q-chief)@normal
    plane_z=float(projection.max()+max(1e-5,abs(projection.max())*1e-9)); L=-plane_z
    if L<=0: raise ValueError('No free-space exit plane between last optical surface and detector')
    cosine=k@normal
    if np.any(cosine<=0): raise ValueError('Exit rays do not propagate toward detector plane')
    t=(plane_z-projection)/cosine; exit_xyz=q+t[:,None]*k
    exit_xy=(exit_xyz-chief)@R[:,:2]; path=last_op[good]+t
    reference_distance=np.sqrt(L*L+np.sum(exit_xy**2,axis=1)); optical_path=path+reference_distance
    opd=optical_path-np.median(optical_path); wavelength=settings.wavelength_um*1e-3
    # Measure actual mapped ray spacing and reject collapsed/caustic exit pupils.
    mapped=np.full((N*N,2),np.nan); mapped[good]=exit_xy; mapped=mapped.reshape(N,N,2)
    gy,gx=np.gradient(mapped,spacing,spacing,axis=(0,1)); jac=gx[...,0]*gy[...,1]-gx[...,1]*gy[...,0]
    local_jac=jac.ravel()[good]; finite=np.isfinite(local_jac)&(np.abs(local_jac)>1e-12)
    if not finite.any(): raise ValueError('Exit pupil sampling is singular or insufficiently connected')
    med=float(np.median(local_jac[finite])); absmed=abs(med)
    if np.any(local_jac[finite]*med<0) or np.min(np.abs(local_jac[finite]))<absmed*.02:
        raise ValueError('Exit pupil folds/caustics detected; scalar gridded pupil approximation is not valid')
    amps=1/np.sqrt(np.where(finite,np.abs(local_jac),absmed))
    tree=cKDTree(exit_xy); distances,_=tree.query(exit_xy,k=2); mapped_step=float(np.median(distances[:,1]))
    if mapped_step<=1e-10: raise ValueError('Collapsed exit pupil')
    center=(exit_xy.max(axis=0)+exit_xy.min(axis=0))/2
    width=float(np.max(np.ptp(exit_xy,axis=0))+2*mapped_step)
    grid_n=max(N,int(np.ceil(width/mapped_step))+1); grid_n=min(2*N+1,grid_n); grid_n+=1-grid_n%2
    dx=width/(grid_n-1); u=(np.arange(grid_n)-grid_n//2)*dx
    xx,yy=np.meshgrid(u+center[0],u+center[1]); coords=np.column_stack((xx.ravel(),yy.ravel()))
    nearest_dist,nearest=tree.query(coords)
    support=nearest_dist<=max(dx,mapped_step)*.80
    try:
        interp=LinearNDInterpolator(exit_xy,np.column_stack((opd,amps)))(coords)
    except Exception as exc: raise ValueError(f'Exit pupil interpolation failed: {exc}') from exc
    bad=~np.isfinite(interp).all(axis=1); interp[bad]=np.column_stack((opd,amps))[nearest[bad]]
    grid_opd=np.where(support,interp[:,0],np.nan).reshape(grid_n,grid_n)
    amplitude=np.where(support,interp[:,1],0).reshape(grid_n,grid_n)
    pupil=amplitude*np.exp(2j*np.pi*np.nan_to_num(grid_opd)/wavelength)
    fft_n=1 << int(math.ceil(math.log2(grid_n*settings.fft_padding)))
    if fft_n>2048: raise ValueError('FFT exceeds 2048² samples; reduce pupil grid or padding')
    def image(a):
        pad=np.zeros((fft_n,fft_n),dtype=complex); lo=fft_n//2-grid_n//2;pad[lo:lo+grid_n,lo:lo+grid_n]=a
        power=np.abs(np.fft.fftshift(np.fft.fft2(np.fft.ifftshift(pad))))**2
        return power/power.sum()
    psf=image(pupil); reference=image(amplitude); image_dx=wavelength*L/(fft_n*dx)
    prf,crop=_integrate_pixels(psf,image_dx,settings.pixel_pitch_um,settings.prf_pixels)
    metrics,mtf,freq=_metrics(psf,image_dx,reference)
    detector_xy=(p[good]-chief)@R[:,:2]; centroid=detector_xy.mean(axis=0)
    chief_local=(chief-det[:3,3])@R[:,:2]
    inside_detector=np.linalg.norm(detector_xy+chief_local,axis=1)<=surfaces[-1].diameter/2
    detector_fraction=float(inside_detector.mean())
    na=float(np.max(np.sqrt(np.maximum(0,1-cosine*cosine))))
    if na>.30: raise ValueError('Exit NA exceeds 0.30; native paraxial diffraction is not applicable')
    warnings=['Scalar near-focus Fourier approximation using a ray-sampled exit plane; not a full vector/Huygens propagation.',
              'Supported mechanical volumes and tessellated CAD surfaces block ray segments unless excluded; ghosts and stray light are not traced. Pupil diffraction is approximate.',
              'Ideal reflection/transmission amplitudes; no polarization, coating phase, absorption, or calibrated irradiance.',
              'PSF intensity normalized to unit sum; PRF normalized within its finite crop. Geometric pupil fraction is not radiometric throughput.']
    stop=project.metadata['optical_sequence'].get('stop_component_id')
    if stop and stop!=surfaces[0].cid: warnings.append('Named stop is not the first component. Launch grid is set by the first component or the explicit entrance diameter, not an automatically imaged entrance pupil.')
    active=inside_detector.copy()
    if 'detector_layout' in project.metadata:
        from .detector_config import DetectorLayout
        layout=DetectorLayout(**project.metadata['detector_layout']).validate()
        active &= np.all(np.abs(detector_xy+chief_local) <=
                         np.array([layout.columns*layout.pitch_x_um,layout.rows*layout.pitch_y_um])/2000,axis=1)
    metrics.update(plane_hits=int(len(valid)),active_hits=int(active.sum()),
                   outside_active=int((~active).sum()),active_launch_fraction=float(active.sum()/launched))
    if capture is not None:
        capture.update(xy=exit_xy, distance=L, opd=opd, density=amps,
                       area=spacing**2/amps**2, origins=history[0][valid],
                       active=active, launched=launched, direction=direction, axes=(ex,ey),
                       surfaces=surfaces, launch_grid=history[0][mask.ravel()],
                       chief=chief_local, mechanics=mechanics)
    if detector_fraction<1: warnings.append(f'{detector_fraction:.2%} of geometrical focal-plane hits are inside the detector clear diameter; the PSF/PRF remain local unbounded-plane responses.')
    if angle>3 or na>.12: warnings.append('Non-negligible exit angle or NA: compare against independent diffraction solver before interpreting PSF.')
    # Neighbor phase-difference diagnostic on the original grid (not padded samples).
    phase_grid=np.full(N*N,np.nan);phase_grid[good]=opd;phase_grid=phase_grid.reshape(N,N)
    differences=np.concatenate([np.abs(np.diff(phase_grid,axis=i)).ravel() for i in (0,1)]); differences=differences[np.isfinite(differences)]
    phase_step=float(differences.max(initial=0)/wavelength)
    if phase_step>.25: warnings.append('Pupil phase changes by >0.25 wave per ray sample; increase pupil sampling and verify convergence.')
    if crop<.95: warnings.append(f'Only {crop:.2%} of computed PSF energy falls in exported PRF crop.')
    if image_dx>settings.pixel_pitch_um*1e-3/2: warnings.append('PSF grid is coarse relative to detector pixels; increase FFT padding or pupil sampling.')
    if any(c.kind=='filter' for c in project.components if c.id in [s.cid for s in surfaces]): warnings.append('Filter treated as ideal, phase-neutral aperture, not physical glass.')
    if settings.focus_offset_mm: warnings.append('Detector locally displaced for this case; overlay does not represent nominal detector position.')
    if project.metadata.get('active_operating_profile'): warnings.append('Operating profile uses first-order geometry changes, not structural/thermal deformation analysis.')
    metrics.update({'launched_rays':launched,'detector_rays':int(len(valid)), 'geometric_detector_clear_fraction':detector_fraction, 'chief_detector_xy_mm':chief_local.tolist(), 'geometric_pupil_fraction':float(len(valid)/launched),
                    'geometric_centroid_xy_mm':centroid.tolist(),'geometric_rms_spot_um':float(np.sqrt(np.mean(np.sum((detector_xy-centroid)**2,axis=1)))*1000),
                    'wavefront_rms_waves_piston_removed':float(np.std(opd)/wavelength), 'max_neighbor_opd_step_waves':phase_step,
                    'exit_na':na,'chief_incidence_deg':float(angle),'psf_sample_spacing_um':image_dx*1000,
                    'exit_plane_to_detector_mm':L,'exit_grid_spacing_mm':dx,'prf_pixel_pitch_um':settings.pixel_pitch_um,'prf_crop_energy_fraction':crop})
    if 'detector_layout' in project.metadata:
        from .detector_config import DetectorLayout
        layout=DetectorLayout(**project.metadata['detector_layout']).validate()
        metrics['detector_layout']=layout.describe()
        metrics['chief_sensor_pixel_xy']=list(layout.pixel_coordinates(*chief_local))
        if layout.pitch_x_um!=settings.pixel_pitch_um or layout.pitch_y_um!=settings.pixel_pitch_um:
            warnings.append('Sensor layout pitch differs from local square PRF sampling; arrays are not full sensor images.')
    from .wavefront_fit import fit_low_order
    metrics['exit_grid_zernike_fit']=fit_low_order(grid_opd/wavelength,amplitude)
    indices=valid[np.linspace(0,len(valid)-1,min(settings.max_ray_overlays,len(valid)),dtype=int)] if settings.max_ray_overlays else []
    rays={str(i):np.stack([h[i] for h in history]) for i in indices}
    return {'engine':ENGINE,'project_name':project.name,'geometry_sha256':geometry_signature(project), 'simulation_project_sha256':simulation_signature(project), 'settings':asdict(settings),
            'detector_component_id':surfaces[-1].cid,'detector_reference_world_xyz_mm':chief.tolist(), 'detector_transform':det.tolist(),
            'metrics':metrics,'stages':stages,'warnings':warnings,'rays':rays,'blocked_rays':blocked_rays,'spot_xy_mm':detector_xy,
            'psf':psf,'prf':prf,'wavefront_waves':grid_opd/wavelength,'pupil_amplitude':amplitude,'mtf':mtf,'frequency_lp_mm':freq}


def image_scene(scene, result):
    """Incoherent, locally shift-invariant image blur; input is already detector-grid radiance samples.

    Zero boundary condition, no absolute radiometry, no spatially varying PSF.
    """
    scene=np.asarray(scene,dtype=float)
    if scene.ndim!=2 or not np.all(np.isfinite(scene)) or np.any(scene<0): raise ValueError('Scene must be finite nonnegative 2-D samples')
    # Preserve flux lost beyond the finite PRF crop, rather than renormalizing scene flux.
    return np.maximum(fftconvolve(scene,result['prf']*result['metrics']['prf_crop_energy_fraction'],mode='same'),0.)


def reference_telescope(kind='cassegrain'):
    """Analytic on-axis, ideal mirror benchmarks; no mechanical occultation tracing."""
    p=Project(name='Native imaging reference — '+kind)
    if kind=='paraboloid':
        aperture=component('aperture','Entrance reference',(0,0,600),diameter=50.)
        mirror=component('mirror','Ideal paraboloid',(0,0,0),diameter=50.,radius=1000.,conic=-1.)
        detector=component('detector','Focal plane',(0,0,500),diameter=20.,pixel_pitch_um=5.)
        p.components=[aperture,mirror,detector]
        obscuration=0.
    elif kind=='cassegrain':
        # Conic with exact two foci: primary focus +325 mm and final focus -110 mm.
        a=260-(325-110)/2; c=(325+110)/2; b2=c*c-a*a
        aperture=component('aperture','Entrance reference',(0,0,390),diameter=200.)
        mirror=component('mirror','Parabolic primary',(0,0,0),diameter=200.,radius=650.,conic=-1.,hole_diameter=40.)
        secondary=component('mirror','Hyperbolic secondary',(0,0,260),diameter=68.,radius=b2/a,conic=-(c/a)**2)
        detector=component('detector','Final focal plane',(0,0,-110),diameter=22.,pixel_pitch_um=5.)
        p.components=[aperture,mirror,secondary,detector]; obscuration=68.
    else: raise ValueError('Unknown reference telescope')
    p.metadata['optical_sequence']={'component_ids':[c.id for c in p.components],'wavelengths_um':[.55, .65, .85],
                                    'field_angles_deg':[[0.,0.]],'stop_component_id':aperture.id}
    p.metadata['native_imaging_defaults']={'entrance_obscuration_mm':obscuration,'launch_sign':-1,'pixel_pitch_um':5.}
    p.metadata['purpose']='Analytic ideal on-axis research benchmark; not a flight instrument or full mechanical obstruction model.'
    p.validate();return p


def project_imaging_defaults(project):
    seq=project.metadata.get('optical_sequence',{})
    defaults=project.metadata.get('native_imaging_defaults',{})
    detector=next((c for c in project.components if seq.get('component_ids') and c.id==seq['component_ids'][-1] and c.kind=='detector'),None)
    values={'wavelength_um':seq.get('wavelengths_um',[.55])[0],
            'field_xy_deg':tuple(seq.get('field_angles_deg',[[0.,0.]])[0]),
            'pixel_pitch_um':float(detector.params.get('pixel_pitch_um',5.)) if detector else 5.}
    values.update({k:v for k,v in defaults.items() if k in ImagingSettings.__dataclass_fields__})
    values['field_xy_deg']=tuple(values['field_xy_deg'])
    return ImagingSettings(**values)


def export_result(result, folder, case_id='case_0001'):
    """Portable HDF5 numerical arrays with physical units and auditable case metadata."""
    import h5py
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    if Path(case_id).name!=case_id or not case_id or any(c in case_id for c in '/\\:'): raise ValueError('Invalid case ID')
    path=folder/(case_id+'.h5'); temp=folder/(case_id+'.h5.tmp')
    meta={k:v for k,v in result.items() if k not in ('rays','blocked_rays','spot_xy_mm','psf','prf','wavefront_waves','pupil_amplitude','mtf','frequency_lp_mm')}
    try:
        with h5py.File(temp,'w') as h:
            h.attrs['format']='oss-native-optical-signature-v1';h.attrs['metadata_json']=json.dumps(meta,allow_nan=False)
            for key in ('psf','prf','wavefront_waves','pupil_amplitude','mtf','frequency_lp_mm','spot_xy_mm'):
                h.create_dataset(key,data=result[key],compression='gzip',shuffle=True)
            h['psf'].attrs['sample_spacing_um']=result['metrics']['psf_sample_spacing_um'];h['psf'].attrs['normalization']='unit_sum_sampled_flux'
            h['prf'].attrs['pixel_pitch_um']=result['metrics']['prf_pixel_pitch_um'];h['prf'].attrs['normalization']='unit_sum_within_crop'
            h['prf'].attrs['crop_energy_fraction']=result['metrics']['prf_crop_energy_fraction'];h['prf'].attrs['axis_order']='yx; center is chief intercept'
            h['wavefront_waves'].attrs['sample_spacing_mm']=result['metrics']['exit_grid_spacing_mm']
            if result['rays']: h.create_dataset('rays_world_xyz_mm',data=np.stack(list(result['rays'].values())),compression='gzip')
            if result.get('blocked_rays'):
                group=h.create_group('blocked_rays_world_xyz_mm')
                for key,ray in result['blocked_rays'].items():group.create_dataset(key,data=ray)
        temp.replace(path)
    finally:
        if temp.exists():temp.unlink()
    (folder/(case_id+'.json')).write_text(json.dumps(meta,indent=2,allow_nan=False),encoding='utf-8')
    from .wavefront_fit import export_fit
    export_fit(result,folder,case_id)
    return path


def sweep(project, base, folder, wavelengths=None, fields=None, focus_offsets=None, profiles=None, progress=None):
    """Cartesian characterization of a fixed explicit path, with per-case failure ledger."""
    from itertools import product
    from .operating_profiles import resolve_profile
    seq=project.metadata.get('optical_sequence',{})
    wavelengths=list(wavelengths if wavelengths is not None else seq.get('wavelengths_um',[base.wavelength_um]))
    fields=list(fields if fields is not None else seq.get('field_angles_deg',[base.field_xy_deg]))
    offsets=list(focus_offsets if focus_offsets is not None else [base.focus_offset_mm]); profiles=list(profiles if profiles is not None else [None])
    cases=list(product(profiles,wavelengths,fields,offsets))
    if not 1<=len(cases)<=1000: raise ValueError('Sweep requires 1–1000 cases')
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    if any(folder.iterdir()): raise ValueError('Choose an empty sweep directory to prevent mixing datasets')
    project.save(folder/'source_project.json')
    rows=[]; entries=[]
    def write_ledger():
        keys=list(dict.fromkeys(k for r in rows for k in r)) or ['case_id','status']
        with (folder/'sweep_metrics.csv').open('w',newline='',encoding='utf-8') as f:
            writer=csv.DictWriter(f,fieldnames=keys);writer.writeheader();writer.writerows(rows)
        (folder/'signature_manifest.json').write_text(json.dumps({'engine':ENGINE,'planned_cases':len(cases),'processed_cases':len(rows),'optical_signatures':entries,'path_base':'directory containing manifest','notes':'Select signatures from a common instrument/operating condition. PRFs are centered local responses, not absolute irradiance.'},indent=2),encoding='utf-8')
    write_ledger()
    for i,(profile,wl,field,offset) in enumerate(cases):
        if progress and progress(i,len(cases)) is False: break
        case=f'case_{i+1:04d}'; row={'case_id':case,'profile':profile or 'nominal','wavelength_um':wl,'field_x_deg':field[0],'field_y_deg':field[1],'focus_offset_mm':offset}
        try:
            active=resolve_profile(project,profile)[0] if profile else project
            result=simulate(active,replace(base,wavelength_um=float(wl),field_xy_deg=tuple(field),focus_offset_mm=float(offset)))
            path=export_result(result,folder,case)
            active.save(folder/(case+'_project.json'))
            row.update({'status':'ok','path':path.name,**{k:v for k,v in result['metrics'].items() if isinstance(v,(int,float))}})
            entries.append({'name':case,'path':path.name,'hdf5_dataset':'prf','field_id':case,'source_family':'native_optical_signature','field_x_deg':float(field[0]),'field_y_deg':float(field[1]),'wavelength_um':float(wl),'pixel_pitch_um':base.pixel_pitch_um,'focus_offset_mm':float(offset),'operating_profile':profile or 'nominal'})
        except Exception as exc: row.update({'status':'failed','error':str(exc)})
        rows.append(row)
        write_ledger()
    if progress: progress(len(rows),len(cases))
    return rows
