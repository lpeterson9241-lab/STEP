"""Shared native imaging result plots (Qt-independent)."""
from matplotlib.figure import Figure
from matplotlib.colors import LogNorm
import numpy as np


def _extent(n,spacing):
    return (-(n//2+.5)*spacing, (n-n//2-.5)*spacing)*2


def plot_result(result, kind, figure=None):
    figure=figure or Figure(figsize=(7,5),layout='constrained')
    figure.clear(); ax=figure.add_subplot(111)
    m=result['metrics']; psf=result['psf']; mid=psf.shape[0]//2
    if kind in ('PSF','PSF log','PRF'):
        prf=kind=='PRF'; data=result['prf'] if prf else psf
        step=m['prf_pixel_pitch_um'] if prf else m['psf_sample_spacing_um']
        norm=LogNorm(vmin=max(data.max()*1e-6,1e-16),vmax=data.max()) if kind=='PSF log' else None
        im=ax.imshow(data,origin='lower',extent=_extent(data.shape[0],step),cmap='inferno',norm=norm,interpolation='nearest')
        figure.colorbar(im,ax=ax,label='Normalized sample energy' if not prf else 'Normalized pixel energy')
        ax.set(xlabel='Detector-local X relative to chief (µm)',ylabel='Detector-local Y relative to chief (µm)',title=kind)
        if not prf:
            limit=min(psf.shape[0]*step/2,max(m['encircled_energy_80_radius_um']*3,step*8))
            ax.set(xlim=(-limit,limit),ylim=(-limit,limit))
    elif kind=='Wavefront':
        data=result['wavefront_waves']; im=ax.imshow(data,origin='lower',extent=_extent(data.shape[0],m['exit_grid_spacing_mm']),cmap='RdBu_r')
        figure.colorbar(im,ax=ax,label='OPD (waves), piston removed');ax.set(xlabel='Exit plane X relative to grid center (mm)',ylabel='Exit plane Y relative to grid center (mm)',title='Exit-plane reference-sphere wavefront')
    elif kind=='Zernike fit':
        from .wavefront_fit import fit_low_order
        fit=m.get('exit_grid_zernike_fit') or fit_low_order(result['wavefront_waves'],result['pupil_amplitude'])
        if fit['status']=='ok':
            coeff=fit['coefficients_waves'];ax.axis('off')
            wl=result['settings']['wavelength_um'];rows=[[k,f'{v:.8g}',f'{v*wl*1000:.8g}'] for k,v in coeff.items()]
            table=ax.table(cellText=rows,colLabels=['Term','Waves','OPD (nm)'],cellLoc='right',loc='center',bbox=[0,.12,1,.78]);table.auto_set_font_size(False);table.set_fontsize(10)
            ax.set_title('Low-order unit-disk fit (not annular orthogonal)')
            ax.text(0,.02,f"Residual RMS: {fit['residual_rms_waves']:.6g} waves | samples: {fit['samples']} | rank: {fit.get('rank','n/a')} | condition: {fit.get('condition_number',0):.3g}",transform=ax.transAxes,fontsize=9)
        else:ax.text(.5,.5,fit['status'],ha='center',transform=ax.transAxes)
    elif kind=='Pupil':
        data=result['pupil_amplitude'];im=ax.imshow(data,origin='lower',extent=_extent(data.shape[0],m['exit_grid_spacing_mm']),cmap='gray')
        figure.colorbar(im,ax=ax,label='Relative amplitude');ax.set(xlabel='Exit plane X (mm)',ylabel='Exit plane Y (mm)',title='Gridded exit pupil')
    elif kind=='Spot':
        xy=result['spot_xy_mm']*1000;ax.scatter(xy[:,0],xy[:,1],s=3,alpha=.4);ax.axhline(0,color='gray',lw=.6);ax.axvline(0,color='gray',lw=.6)
        ax.set(aspect='equal',xlabel='Detector-local X (µm)',ylabel='Detector-local Y (µm)',title='Geometrical ray intersections relative to chief')
    elif kind=='Detector MTF':
        from .advanced_analysis import detector_mtf
        f,ox,oy,dx,dy,px,py=detector_mtf(result)
        for v,label in [(ox,'Optical X'),(oy,'Optical Y'),(dx,'Presampled X'),(dy,'Presampled Y')]:ax.plot(f,v,label=label)
        ax.axvline(500/px,ls=':',color='gray',label='Nyquist X');ax.axvline(500/py,ls='--',color='gray',label='Nyquist Y');ax.set(xlabel='cycles/mm',ylabel='MTF',ylim=(0,1.03),title='Optical and ideal pixel aperture MTF');ax.legend();ax.grid(alpha=.25)
    elif kind=='MTF':
        mtf=result['mtf'];freq=result['frequency_lp_mm'];ax.plot(freq[mid:],mtf[mid,mid:],label='Detector X');ax.plot(freq[mid:],mtf[mid:,mid],label='Detector Y',linestyle='--');ax.axvline(500/m['prf_pixel_pitch_um'],color='gray',linestyle=':',label='Detector Nyquist');ax.set(xlabel='Spatial frequency (cycles/mm)',ylabel='MTF',ylim=(0,1.03),title='Optical MTF from sampled PSF');ax.grid(alpha=.25);ax.legend()
    elif kind=='Encircled energy':
        n=psf.shape[0];u=(np.arange(n)-n//2)*m['psf_sample_spacing_um'];x,y=np.meshgrid(u,u);cx,cy=np.asarray(m['psf_centroid_xy_mm'])*1000;r=np.hypot(x-cx,y-cy).ravel();idx=np.argsort(r)
        ax.plot(r[idx],np.cumsum(psf.ravel()[idx]));ax.axhline(.8,ls=':',color='gray');ax.set(xlim=(0,min(r.max(),max(4*m['encircled_energy_80_radius_um'],10*m['psf_sample_spacing_um']))),ylim=(0,1.01),xlabel='Radius about PSF centroid (µm)',ylabel='Fraction of sampled energy',title='Encircled energy');ax.grid(alpha=.25)
    else: raise ValueError(f'Unknown plot {kind}')
    return figure
