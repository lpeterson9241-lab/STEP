import numpy as np
import pytest
from optical_studio.advanced_analysis import radial_basis,fit_zernike,detector_mtf
from optical_studio.benchmark_compare import compare

@pytest.mark.parametrize('eps',[0.,.35,.7])
def test_annular_orthogonality(eps):
    t,w=np.polynomial.legendre.leggauss(100);r=np.sqrt((1+eps**2+(1-eps**2)*t)/2)
    cols=[]
    for n in (0,2,4,6):
        p,c=radial_basis(n,0,eps);cols.append(r[:,None]**p@c)
    A=np.column_stack(cols);np.testing.assert_allclose(A.T@(w[:,None]/2*A),np.eye(4),atol=1e-9)

def test_annular_recovery():
    x,y=np.meshgrid(np.linspace(-1,1,81),np.linspace(-1,1,81));r=np.hypot(x,y);eps=.3;p,c=radial_basis(2,0,eps);z=.25*((r[...,None]**p)@c);fit=fit_zernike(z,(r>=eps)&(r<=1),4,eps)
    assert fit['status']=='ok';assert fit['residual_rms_waves']<1e-12
    assert next(v['waves'] for v in fit['coefficients'] if v['n']==2 and v['m']==0)==pytest.approx(.25)

def test_mtf():
    r={'frequency_lp_mm':np.array([-100,0,100]),'mtf':np.ones((3,3)),'metrics':{'prf_pixel_pitch_um':5,'detector_layout':{'pitch_x_um':5,'pitch_y_um':10}}}
    f,ox,oy,dx,dy,*_=detector_mtf(r);assert dx[-1]==pytest.approx(2/np.pi);assert dy[-1]==pytest.approx(0,abs=1e-12)

def test_compare():
    a=np.eye(3);assert compare(a,2*a,1,1)['normalized_l1']==0
    with pytest.raises(ValueError):compare(a,a,1,2)
