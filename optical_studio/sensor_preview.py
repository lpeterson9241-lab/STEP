"""Illustrative incoherent sum of normalized local PSFs on a rectangular sensor.
No radiometric weighting, detector noise, or extrapolation beyond computed PSFs.
"""
import numpy as np
from .detector_config import DetectorLayout

MAX_PIXELS=4_194_304

def accumulate_psf(sensor,layout,psf,dx_mm,chief_xy_mm):
    layout.validate()
    if sensor.shape!=(layout.rows,layout.columns):raise ValueError('Sensor shape mismatch')
    if psf.ndim!=2 or dx_mm<=0 or not np.isfinite(psf).all() or np.any(psf<0):raise ValueError('Invalid PSF')
    def overlaps(n,pitch,ns,center):
        pitch=pitch/1000; x=(np.arange(ns)-ns//2)*dx_mm+center
        pix=(np.arange(n)-(n-1)/2)*pitch
        ids=np.flatnonzero((pix+pitch/2>x[0]-dx_mm/2)&(pix-pitch/2<x[-1]+dx_mm/2))
        q=pix[ids,None];a=np.maximum(0,np.minimum(q+pitch/2,x+dx_mm/2)-np.maximum(q-pitch/2,x-dx_mm/2))/dx_mm
        return ids,a
    ix,ax=overlaps(layout.columns,layout.pitch_x_um,psf.shape[1],chief_xy_mm[0]);iy,ay=overlaps(layout.rows,layout.pitch_y_um,psf.shape[0],chief_xy_mm[1])
    if not len(ix) or not len(iy):return 0.
    # Sparse overlap matrices avoid dense matrix products over empty regions.
    from scipy.sparse import csr_matrix
    patch=(csr_matrix(ax)@(csr_matrix(ay)@psf).T).T
    sensor[np.ix_(iy,ix)]+=patch
    return float(patch.sum())

def build_preview(folder,rows,layout):
    from pathlib import Path
    import h5py,json
    layout.validate()
    if layout.rows*layout.columns>MAX_PIXELS:raise ValueError('Sensor preview limited to 4,194,304 pixels')
    folder=Path(folder);sensor=np.zeros((layout.rows,layout.columns));ledger=[]
    for row in rows:
        if row['status']!='ok':continue
        with h5py.File(folder/row['path'],'r') as h:
            m=json.loads(h.attrs['metadata_json'])['metrics'];fraction=accumulate_psf(sensor,layout,h['psf'][...],m['psf_sample_spacing_um']/1000,m['chief_detector_xy_mm'])
        ledger.append({'case_id':row['case_id'],'fraction_on_rectangle':fraction})
    np.save(folder/'sensor_preview.npy',sensor)
    (folder/'sensor_preview.json').write_text(json.dumps({'layout':layout.describe(),'axis_order':'yx, row increases with detector local +Y','weighting':'equal unit normalized PSF per successful case; no throughput or radiometry; rectangular active area only','cases':ledger},indent=2))
    return sensor
