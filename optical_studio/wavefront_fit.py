"""Low-order real Zernike fit on a normalized circular exit-grid reference.
Masked pupils use least squares, not an annular orthogonal basis.
"""
import numpy as np

def fit_low_order(wave,amplitude):
    wave=np.asarray(wave); amplitude=np.asarray(amplitude)
    if wave.ndim!=2 or wave.shape!=amplitude.shape or wave.shape[0]!=wave.shape[1]:raise ValueError('Expected matching square grids')
    u=np.linspace(-1,1,wave.shape[0]);x,y=np.meshgrid(u,u);r2=x*x+y*y
    mask=np.isfinite(wave)&(amplitude>0)&(r2<=1)
    x=x[mask];y=y[mask];r2=r2[mask]
    terms=[np.ones_like(x),2*x,2*y,np.sqrt(3)*(2*r2-1),np.sqrt(6)*(x*x-y*y),np.sqrt(6)*2*x*y,np.sqrt(8)*x*(3*r2-2),np.sqrt(8)*y*(3*r2-2),np.sqrt(8)*(x**3-3*x*y*y),np.sqrt(8)*(3*x*x*y-y**3),np.sqrt(5)*(6*r2*r2-6*r2+1)]
    A=np.column_stack(terms);z=wave[mask]
    if len(z)<len(terms):return {'status':'insufficient samples'}
    c,_,rank,s=np.linalg.lstsq(A,z,rcond=None)
    if rank<len(terms) or s[0]/s[-1]>1e6:return {'status':'ill-conditioned fit'}
    names=['piston','tilt_x','tilt_y','defocus','astig_x','astig_xy','coma_x','coma_y','trefoil_x','trefoil_y','primary_spherical']
    return {'status':'ok','basis':'real unit-disk Zernike polynomials; unweighted least squares on valid exit-grid samples; not annular orthogonal coefficients','coefficients_waves':dict(zip(names,map(float,c))),'residual_rms_waves':float(np.sqrt(np.mean((A@c-z)**2))),'samples':int(len(z)), 'rank':int(rank),'condition_number':float(s[0]/s[-1]),'input_rms_waves':float(np.std(z)), 'input_peak_to_valley_waves':float(np.ptp(z)), 'grid_side':int(wave.shape[0]), 'valid_disk_fraction':float(mask.sum()/np.count_nonzero(np.meshgrid(u,u)[0]**2+np.meshgrid(u,u)[1]**2<=1))}


def export_fit(result,folder,name):
    import csv,json
    from pathlib import Path
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    fit=result['metrics'].get('exit_grid_zernike_fit') or fit_low_order(result['wavefront_waves'],result['pupil_amplitude'])
    wavelength=result['settings']['wavelength_um']
    data={'fit':fit,'settings':result['settings'],'wavelength_um':wavelength,'reference':'piston-removed exit-plane reference sphere'}
    (folder/f'{name}_zernike.json').write_text(json.dumps(data,indent=2),encoding='utf-8')
    with (folder/f'{name}_zernike.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f);w.writerow(['term','coefficient_waves','coefficient_nm'])
        for term,c in fit.get('coefficients_waves',{}).items():w.writerow([term,c,c*wavelength*1000])
    return data
