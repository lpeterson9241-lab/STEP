"""Automatic opaque analytic mechanical volumes. No scattering; imported geometry uses finite triangle segments."""
import numpy as np
from .assembly import world_matrix

KINDS={'housing','baffle','mirror_mount','vane_stack','spider','optical_bench','cad'}

def box_hit(p,d,t,lo,hi):
    a=np.zeros(len(p)); b=t.copy(); valid=np.ones(len(p),bool)
    for j in range(3):
        moving=np.abs(d[:,j])>1e-14
        valid &= moving | ((p[:,j]>=lo[j])&(p[:,j]<=hi[j]))
        u=np.divide(lo[j]-p[:,j],d[:,j],out=np.full(len(p),-np.inf),where=moving)
        v=np.divide(hi[j]-p[:,j],d[:,j],out=np.full(len(p),np.inf),where=moving)
        a=np.maximum(a,np.minimum(u,v));b=np.minimum(b,np.maximum(u,v))
    return valid&(b>a+1e-8)

def ring_hit(p,d,t,inner,outer,zlo,zhi):
    # Intersect axial slab and outer cylinder; maximum radius on that interval
    # occurs at an endpoint, so the inner void can be excluded exactly.
    a=np.zeros(len(p));b=t.copy(); dz=d[:,2]; moving=np.abs(dz)>1e-14
    valid=moving|((p[:,2]>=zlo)&(p[:,2]<=zhi))
    u=np.divide(zlo-p[:,2],dz,out=np.full(len(p),-np.inf),where=moving)
    v=np.divide(zhi-p[:,2],dz,out=np.full(len(p),np.inf),where=moving)
    a=np.maximum(a,np.minimum(u,v));b=np.minimum(b,np.maximum(u,v))
    A=np.sum(d[:,:2]**2,axis=1); B=np.sum(p[:,:2]*d[:,:2],axis=1); C=np.sum(p[:,:2]**2,axis=1)-outer**2
    moving=A>1e-20; disc=B*B-A*C; valid &= np.where(moving,disc>=0,C<=0)
    root=np.sqrt(np.maximum(disc,0));u=np.divide(-B-root,A,out=np.full(len(p),-np.inf),where=moving);v=np.divide(-B+root,A,out=np.full(len(p),np.inf),where=moving)
    a=np.maximum(a,u);b=np.minimum(b,v);good=valid&(b>a+1e-8)
    ids=np.flatnonzero(good); out=np.zeros(len(p),bool)
    if len(ids):
        r0=np.sum((p[ids,:2]+a[ids,None]*d[ids,:2])**2,axis=1);r1=np.sum((p[ids,:2]+b[ids,None]*d[ids,:2])**2,axis=1)
        out[ids]=True if inner==0 else np.maximum(r0,r1)>inner**2+1e-10
    return out

def opaque_ids(project):
    # Automatic policy: explicit exclusions are visualization-only.
    excluded=set(project.metadata.get("transparent_component_ids", []))
    return {c.id for c in project.components if c.kind in KINDS and c.id not in excluded}

def compile_obstructions(project):
    ids=opaque_ids(project); result=[]
    for c in project.components:
        if c.id not in ids:continue
        if c.kind not in KINDS:raise ValueError(f'Unsupported opaque geometry: {c.name}')
        if c.enabled:
            mesh=None
            if c.kind=='cad':
                from .cad_exchange import tessellate_component
                vertices,faces=tessellate_component(c,tolerance=0.1)
                mesh=np.asarray(vertices)[np.asarray(faces)]
                if not len(mesh) or not np.isfinite(mesh).all():raise ValueError(f'Invalid opaque CAD geometry: {c.name}')
            result.append((c,world_matrix(project,c.id),mesh))
    if ids-{c.id for c in project.components}:raise ValueError('Opaque component ID no longer exists; edit obstruction settings')
    return result

def blocked_segments(objects,p,d,t):
    blocked=np.zeros(len(p),bool); counts={}
    for c,w,mesh in objects:
        if c is None:
            from .native_imaging import intersect
            distance,local,_,valid=intersect(mesh,p,d)
            radius=np.hypot(local[:,0],local[:,1])
            hit=valid & (distance<t-1e-7) & (radius<=mesh.diameter/2) & (radius>=mesh.hole/2)
            key=f'Mirror crossing: {mesh.label} [{mesh.cid}]'
            counts[key]=int((hit & ~blocked).sum())
            blocked |= hit
            continue
        q=(p-w[:3,3])@w[:3,:3]; k=d@w[:3,:3]; v=c.params
        def ring(i,o,l,h):return ring_hit(q,k,t,i/2,o/2,l,h)
        if c.kind=='cad':
            hit=triangle_hit(q,k,t,mesh)
        elif c.kind in ('housing','baffle','mirror_mount'):
            hit=ring(v['inner_diameter'],v['outer_diameter'],-v['length']/2,v['length']/2)
        elif c.kind=='vane_stack':
            hit=np.zeros(len(p),bool)
            for j in range(v['vane_count']):
                z=(j-(v['vane_count']-1)/2)*v['spacing'];hit |= ring(v['inner_diameter'],v['outer_diameter'],z,z+v['vane_thickness'])
        elif c.kind=='optical_bench':
            half=np.array([v['width'],v['length'],v['thickness']])/2;hit=box_hit(q,k,t,-half,half)
        else:
            z=v['thickness']/2;hit=ring(0,v['hub_diameter'],-z,z)
            for j in range(v['arm_count']):
                a=2*np.pi*j/v['arm_count']; R=np.array([[np.cos(a),-np.sin(a),0],[np.sin(a),np.cos(a),0],[0,0,1]])
                hit |= box_hit(q@R,k@R,t,[v['hub_diameter']/2,-v['arm_width']/2,-z],[v['outer_diameter']/2,v['arm_width']/2,z])
        counts[c.name+' ['+c.id+']']=int((hit&~blocked).sum());blocked|=hit
    return blocked,counts


def triangle_hit(p,d,t,triangles):
    """Two-sided triangle intersections on finite segments, bounded memory.
    Surface crossing only; does not classify rays launched inside a closed solid.
    """
    out=np.zeros(len(p),bool)
    candidates=np.flatnonzero(box_hit(p,d,t,triangles.min(axis=(0,1))-1e-8,triangles.max(axis=(0,1))+1e-8))
    for start in range(0,len(triangles),256):
        tri=triangles[start:start+256]; a=tri[:,0]; e1=tri[:,1]-a; e2=tri[:,2]-a
        for k in range(0,len(candidates),128):
            ids=candidates[k:k+128]; ids=ids[~out[ids]]
            if not len(ids):continue
            h=np.cross(d[ids,None,:],e2[None,:,:]); det=np.sum(e1*h,axis=2)
            valid=np.abs(det)>1e-12; inv=np.divide(1.,det,out=np.zeros_like(det),where=valid)
            delta=p[ids,None,:]-a; u=np.sum(delta*h,axis=2)*inv
            q=np.cross(delta,e1); v=np.sum(d[ids,None,:]*q,axis=2)*inv
            dist=np.sum(e2*q,axis=2)*inv
            out[ids]|=np.any(valid&(u>=-1e-9)&(v>=-1e-9)&(u+v<=1+1e-9)&(dist>1e-8)&(dist<t[ids,None]-1e-8),axis=1)
        if np.all(out[candidates]):break
    return out


def first_block_distance(objects,p,d,t):
    """Locate first opaque crossing by monotone finite-segment prefix tests.
    Only call on already blocked rays; accuracy bounded by intersection tolerances.
    """
    lo=np.zeros_like(t);hi=t.copy()
    for _ in range(24):
        mid=(lo+hi)/2
        hit,_=blocked_segments(objects,p,d,mid)
        hi=np.where(hit,mid,hi);lo=np.where(hit,lo,mid)
    return hi
