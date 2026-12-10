"""Portable physical response arrays for general optical image processing.
Arrays remain nonnegative unit-sum responses, not signed correlation kernels.
"""
from pathlib import Path
import json
import numpy as np


def validate_response(array):
    a=np.asarray(array,dtype=np.float64)
    if a.ndim!=2 or min(a.shape)<1 or not np.all(np.isfinite(a)) or np.any(a<0) or not np.isfinite(a.sum()) or a.sum()<=0:
        raise ValueError('Response must be a finite, nonnegative, nonempty 2-D intensity array with positive sum')
    return a/a.sum()


def load_response(path, dataset='prf'):
    path=Path(path); ext=path.suffix.lower()
    if ext in ('.h5','.hdf5','.hdf'):
        import h5py
        with h5py.File(path,'r') as f: a=f[dataset][...]
    elif ext=='.npy': a=np.load(path,allow_pickle=False)
    elif ext=='.npz':
        with np.load(path,allow_pickle=False) as f: a=f[dataset]
    elif ext in ('.csv','.txt','.dat'):
        try:a=np.loadtxt(path,delimiter=',',ndmin=2)
        except ValueError:a=np.loadtxt(path,ndmin=2)
    else: raise ValueError(f'Unsupported response format: {ext}')
    return validate_response(a)


def export_responses(result, folder, name='signature', formats=('h5','npy','npz','csv')):
    """Export physical PSF and pixel-integrated PRF independently; no phase shifts or filtering."""
    import h5py
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    if not name or not all(c.isalnum() or c in '_-' for c in name):raise ValueError('Invalid response name')
    formats=tuple(formats)
    if not formats or not set(formats)<= {'h5','npy','npz','csv'}:raise ValueError('Unsupported export format')
    arrays={k:validate_response(result[k]) for k in ('psf','prf')}
    meta={'name':name,'normalization':'unit_sum','array_order':'yx','settings':result['settings'],
          'psf_sample_spacing_um':result['metrics']['psf_sample_spacing_um'],
          'prf_pixel_pitch_um':result['metrics']['prf_pixel_pitch_um'],
          'prf_crop_energy_fraction':result['metrics']['prf_crop_energy_fraction'],
          'project_sha256':result['simulation_project_sha256'],'warnings':result['warnings']}
    layout=result['metrics'].get('detector_layout')
    if layout:
        from .sensor_preview import accumulate_psf
        from .detector_config import DetectorLayout
        n=result['prf'].shape[0]
        local=DetectorLayout(columns=n,rows=n,pitch_x_um=layout['pitch_x_um'],pitch_y_um=layout['pitch_y_um'])
        rect=np.zeros((n,n));fraction=accumulate_psf(rect,local,arrays['psf'],meta['psf_sample_spacing_um']/1000,(0,0))
        arrays['prf_rectangular_pixels']=validate_response(rect)
        meta['rectangular_prf']={'pitch_x_um':local.pitch_x_um,'pitch_y_um':local.pitch_y_um,'crop_energy_fraction':fraction,'shape_yx':[n,n]}
    if 'h5' in formats:
        with h5py.File(folder/f'{name}.h5','x') as f:
            for k,a in arrays.items(): f.create_dataset(k,data=a,compression='gzip',shuffle=True)
            f['psf'].attrs['sample_spacing_um']=meta['psf_sample_spacing_um'];f['prf'].attrs['pixel_pitch_um']=meta['prf_pixel_pitch_um']
            if 'prf_rectangular_pixels' in arrays:
                f['prf_rectangular_pixels'].attrs['pitch_x_um']=meta['rectangular_prf']['pitch_x_um'];f['prf_rectangular_pixels'].attrs['pitch_y_um']=meta['rectangular_prf']['pitch_y_um']
            f.attrs['metadata_json']=json.dumps(meta,allow_nan=False)
    if 'npz' in formats:np.savez_compressed(folder/f'{name}.npz',**arrays)
    for k,a in arrays.items():
        if 'npy' in formats:np.save(folder/f'{name}_{k}.npy',a,allow_pickle=False)
        if 'csv' in formats:np.savetxt(folder/f'{name}_{k}.csv',a,delimiter=',',fmt='%.17g')
    meta['files']={fmt:({k:f'{name}_{k}.{fmt}' for k in arrays} if fmt in ('npy','csv') else {'path':f'{name}.{fmt}','datasets':list(arrays)}) for fmt in formats}
    (folder/f'{name}_metadata.json').write_text(json.dumps(meta,indent=2,allow_nan=False),encoding='utf-8')
    from .wavefront_fit import export_fit
    if "wavefront_waves" in result:export_fit(result,folder,name)
    return meta
