"""Post-processing for scientific optical bench characterization; no retracing.
Annular basis is explicitly defined here, not a Zemax indexing convention.
"""
import numpy as np
from numpy.polynomial.legendre import leggauss


def radial_basis(n,m,epsilon):
    """Area-normalized radial polynomial, positive leading coefficient.
    Orthogonalize powers r^m,r^(m+2),... on the annulus using Gauss quadrature.
    Angular normalization is applied separately.
    """
    if not (0<=epsilon<1 and 0<=m<=n<=10 and (n-m)%2==0):
        raise ValueError('Invalid radial order or obscuration')
    t,w=leggauss(48); s=(1+epsilon**2+(1-epsilon**2)*t)/2
    powers=np.arange(m,n+1,2); V=s[:,None]**(powers/2)
    Q,R=np.linalg.qr(np.sqrt(w[:,None]/2)*V)
    c=np.linalg.solve(R,np.eye(len(powers))[:,-1]); c*=np.sign(c[-1])
    return powers,c


def fit_zernike(wave,amplitude,order=4,epsilon=0.,radius_fraction=1.):
    """Fit real area-normalized disk/annular modes on an explicitly chosen circle.
    radius_fraction is relative to half the array width (sample-center span).
    A masked annulus is not necessarily orthogonal on the actual sampled support.
    """
    wave=np.asarray(wave,float); amplitude=np.asarray(amplitude,float)
    if wave.ndim!=2 or wave.shape!=amplitude.shape or wave.shape[0]!=wave.shape[1] or not 0<radius_fraction<=1 or not 0<=epsilon<1 or not isinstance(order,int) or not 0<=order<=10:raise ValueError('Invalid pupil or fit settings')
    u=np.linspace(-1,1,wave.shape[0])/radius_fraction;x,y=np.meshgrid(u,u);r=np.hypot(x,y);theta=np.arctan2(y,x)
    ann=(r>=epsilon)&(r<=1); mask=ann&np.isfinite(wave)&(amplitude>0)
    rr=r[mask]; tt=theta[mask]; cols=[]; labels=[]
    for n in range(order+1):
        for m in range(n%2,n+1,2):
            p,c=radial_basis(n,m,epsilon); rad=(rr[:,None]**p)@c
            for trig in (('cos','sin') if m else ('radial',)):
                cols.append(rad if not m else np.sqrt(2)*rad*(np.cos(m*tt) if trig=='cos' else np.sin(m*tt)))
                labels.append((n,m,trig))
    A=np.column_stack(cols); z=wave[mask]
    if len(z)<len(cols):return {'status':'insufficient samples'}
    c,_,rank,s=np.linalg.lstsq(A,z,rcond=None)
    if rank<len(cols) or s[0]/s[-1]>1e6:return {'status':'ill-conditioned fit'}
    return {'status':'ok','basis':'real area-normalized annular radial QR; explicit (n,m,angular) labels; not Zemax indexing','order':order,'epsilon':epsilon,'radius_fraction':radius_fraction,'samples':int(len(z)),'rank':int(rank),'condition_number':float(s[0]/s[-1]),'residual_rms_waves':float(np.sqrt(np.mean((A@c-z)**2))),'input_rms_waves':float(np.std(z)),'valid_annulus_fraction':float(mask.sum()/ann.sum()),'coefficients':[{'n':n,'m':m,'angular':a,'waves':float(v)} for (n,m,a),v in zip(labels,c)]}


def detector_mtf(result):
    """Presampled optical times ideal rectangular pixel aperture MTF, not aliased MTF."""
    f=np.asarray(result['frequency_lp_mm']); m=np.asarray(result['mtf']); mid=len(f)//2
    layout=result['metrics'].get('detector_layout',{}); pitch=result['metrics']['prf_pixel_pitch_um']
    px=layout.get('pitch_x_um',pitch);py=layout.get('pitch_y_um',pitch)
    f=f[mid:]; ox=m[mid,mid:];oy=m[mid:,mid]
    return f,ox,oy,ox*np.abs(np.sinc(f*px/1000)),oy*np.abs(np.sinc(f*py/1000)),px,py


def export_advanced(result,folder,name,order=4,epsilon=0.,radius_fraction=1.):
    import csv,json
    from pathlib import Path
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    fit=fit_zernike(result['wavefront_waves'],result['pupil_amplitude'],order,epsilon,radius_fraction)
    wl=result['settings']['wavelength_um'];fit['wavelength_um']=wl
    (folder/f'{name}_advanced_zernike.json').write_text(json.dumps(fit,indent=2,allow_nan=False))
    with (folder/f'{name}_advanced_zernike.csv').open('w',newline='') as out:
        w=csv.writer(out);w.writerow(['n','m','angular','waves','nm'])
        for row in fit.get('coefficients',[]):w.writerow([row['n'],row['m'],row['angular'],row['waves'],row['waves']*wl*1000])
    f,ox,oy,dx,dy,px,py=detector_mtf(result)
    np.savetxt(folder/f'{name}_detector_mtf.csv',np.column_stack([f,ox,oy,dx,dy]),delimiter=',',header='cycles_per_mm,optical_x,optical_y,presampled_x,presampled_y',comments='')
    (folder/f'{name}_detector_mtf.json').write_text(json.dumps({'pitch_x_um':px,'pitch_y_um':py,'model':'ideal full-fill rectangular pixel; presampled, no aliasing or diffusion'},indent=2))
    return fit


def main():
    import argparse
    from .saved_results import load_saved_result
    from pathlib import Path
    from datetime import datetime
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('result');p.add_argument('--order',type=int,default=4);p.add_argument('--epsilon',type=float,default=0);p.add_argument('--radius-fraction',type=float,default=1);p.add_argument('--output');a=p.parse_args()
    out=Path(a.output) if a.output else Path('outputs')/('advanced_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    fit=export_advanced(load_saved_result(a.result),out,'analysis',a.order,a.epsilon,a.radius_fraction);print(out,fit['status'])

if __name__=='__main__':main()


def show_advanced(parent,result):
    from PySide6.QtWidgets import QDialog,QFormLayout,QSpinBox,QDoubleSpinBox,QPushButton,QPlainTextEdit,QMessageBox
    from .theme import DIALOG_STYLE
    from .sweep_inputs import new_output_folder
    dlg=QDialog(parent);dlg.setWindowTitle('Advanced wavefront and detector analysis');dlg.setStyleSheet(DIALOG_STYLE);dlg.resize(680,600)
    form=QFormLayout(dlg);order=QSpinBox();order.setRange(0,10);order.setValue(4)
    eps=QDoubleSpinBox();eps.setDecimals(4);eps.setRange(0,.99);rad=QDoubleSpinBox();rad.setDecimals(4);rad.setRange(.01,1);rad.setValue(1)
    form.addRow('Maximum radial order',order);form.addRow('Annular inner/outer radius ratio',eps);form.addRow('Outer radius / grid half-span',rad)
    report=QPlainTextEdit();report.setReadOnly(True);form.addRow(report)
    def calculate():
        import json
        try:
            fit=fit_zernike(result['wavefront_waves'],result['pupil_amplitude'],order.value(),eps.value(),rad.value());report.setPlainText(json.dumps(fit,indent=2))
        except Exception as e:QMessageBox.warning(dlg,'Fit failed',str(e))
    def export():
        try:
            out=new_output_folder(result['project_name'],kind='advanced');export_advanced(result,out,'analysis',order.value(),eps.value(),rad.value());QMessageBox.information(dlg,'Export complete',str(out))
        except Exception as e:QMessageBox.warning(dlg,'Export failed',str(e))
    b=QPushButton('Calculate fit');b.clicked.connect(calculate);form.addRow(b);b=QPushButton('Export fit and detector MTF');b.clicked.connect(export);form.addRow(b);dlg.exec()
