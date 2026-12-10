"""Compare registered, equally sampled intensity arrays from independent solvers."""
import numpy as np

def compare(a,b,spacing_a_um,spacing_b_um):
    a=np.asarray(a,float);b=np.asarray(b,float)
    if a.ndim!=2 or a.shape!=b.shape or not np.isfinite(a).all() or not np.isfinite(b).all() or min(a.min(),b.min())<0 or min(a.sum(),b.sum())<=0:raise ValueError('Expected matching finite nonnegative 2D arrays with positive energy')
    if not (np.isfinite([spacing_a_um,spacing_b_um]).all() and min(spacing_a_um,spacing_b_um)>0 and np.isclose(spacing_a_um,spacing_b_um,rtol=1e-8,atol=0)):raise ValueError('Physical sampling mismatch; register and resample externally first')
    a=a/a.sum();b=b/b.sum();y,x=np.indices(a.shape);x=(x-(a.shape[1]-1)/2)*spacing_a_um;y=(y-(a.shape[0]-1)/2)*spacing_a_um
    def centroid(v):return np.array([(x*v).sum(),(y*v).sum()])
    return {'shape':list(a.shape),'spacing_um':spacing_a_um,'normalized_l1':float(np.abs(a-b).sum()),'normalized_rmse':float(np.sqrt(np.mean((a-b)**2))),'peak_ratio':float(a.max()/b.max()),'centroid_delta_xy_um':(centroid(a)-centroid(b)).tolist(),'assumptions':'same physical coordinates, orientation, crop, wavelength, field and intensity convention; no automatic registration'}

def main():
    import argparse,json
    from pathlib import Path
    from .saved_results import load_saved_result
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('native_h5');p.add_argument('reference_npy');p.add_argument('--reference-spacing-um',type=float,required=True);p.add_argument('--output',required=True);a=p.parse_args();r=load_saved_result(a.native_h5)
    metrics=compare(r['psf'],np.load(a.reference_npy,allow_pickle=False),r['metrics']['psf_sample_spacing_um'],a.reference_spacing_um);out=Path(a.output);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(metrics,indent=2));print(out)
if __name__=='__main__':main()
