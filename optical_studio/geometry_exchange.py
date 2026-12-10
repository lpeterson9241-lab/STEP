"""Mechanical import/export. Mesh geometry is never a precision optical prescription."""
from pathlib import Path
from copy import deepcopy
import shutil, json
import numpy as np

MESH_EXT={'.stl','.obj','.ply','.glb','.gltf','.off'}
SOLID_EXT={'.step','.stp','.iges','.igs','.brep'}


def load_mesh(path,scale_mm=1.):
    import trimesh
    path=Path(path)
    if path.suffix.lower() not in MESH_EXT:raise ValueError('Not a supported mesh')
    if not np.isfinite(scale_mm) or scale_mm<=0:raise ValueError('Positive millimetres per file unit required')
    # Apply scene-node transforms before flattening. Preserve coordinates, never auto-center or auto-scale.
    scene=trimesh.load(str(path),force='scene',process=False)
    parts=[]
    for node in scene.graph.nodes_geometry:
        matrix,key=scene.graph[node]; mesh=scene.geometry[key].copy()
        if not isinstance(mesh,trimesh.Trimesh):raise ValueError('Only triangle surface geometry is supported')
        mesh.apply_transform(matrix);parts.append(mesh)
    if not parts:raise ValueError('No mesh faces found')
    mesh=trimesh.util.concatenate(parts);v=np.asarray(mesh.vertices)*scale_mm;f=np.asarray(mesh.faces,dtype=int)
    if not len(v) or not len(f) or not np.all(np.isfinite(v)) or f.min()<0 or f.max()>=len(v):raise ValueError('Invalid mesh geometry')
    return v,f


def import_solid(path):
    from .cad_exchange import require_cadquery
    cq=require_cadquery();path=Path(path);suffix=path.suffix.lower()
    if suffix in ('.step','.stp'):return cq.importers.importStep(str(path)).val()
    if suffix=='.brep':return cq.Shape.importBrep(str(path))
    if suffix in ('.iges','.igs'):
        from OCP.IGESControl import IGESControl_Reader
        from OCP.IFSelect import IFSelect_RetDone
        reader=IGESControl_Reader()
        if reader.ReadFile(str(path))!=IFSelect_RetDone:raise ValueError('IGES reader rejected file')
        reader.TransferRoots();return cq.Shape.cast(reader.OneShape())
    raise ValueError(f'Unsupported solid format {suffix}')


def save_project_bundle(project,folder):
    """Copy asset geometry into a portable folder; mesh references become standalone PLY."""
    import trimesh
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    if any(folder.iterdir()):raise ValueError('Choose an empty bundle directory')
    p=deepcopy(project);assets=folder/'assets';assets.mkdir()
    for c in p.components:
        if not c.cad_file:continue
        source=Path(c.cad_file);suffix=source.suffix.lower()
        if suffix in MESH_EXT:
            v,f=load_mesh(source,float(c.metadata.get('mesh_scale_mm',1.)))
            target=assets/(c.id+'.ply');trimesh.Trimesh(vertices=v,faces=f,process=False).export(target)
            c.metadata['mesh_scale_mm']=1.
        else:
            if suffix not in SOLID_EXT:raise ValueError(f'Unsupported asset {source}')
            target=assets/(c.id+suffix);shutil.copy2(source,target)
        c.cad_file=str(target.relative_to(folder))
    p.save(folder/'project.json');return folder/'project.json'


def export_mesh_project(project,path):
    import trimesh
    from .cad_exchange import tessellate_component
    from .assembly import world_matrix
    from .geometry import preview_surfaces
    path=Path(path);ext=path.suffix.lower()
    if ext not in ('.stl','.obj','.ply','.glb'):raise ValueError('Export supports STL, OBJ, PLY, GLB')
    meshes=[]
    for c in project.components:
        if not c.enabled or c.kind=='assembly':continue
        vertices,faces=tessellate_component(c);w=world_matrix(project,c.id)
        vertices=vertices@w[:3,:3].T+w[:3,3]
        # glTF convention metres; other mesh formats are exported in mm.
        if ext=='.glb':vertices=vertices/1000
        meshes.append(trimesh.Trimesh(vertices=vertices,faces=faces,process=False))
    if not meshes:raise ValueError('No enabled geometry to export')
    trimesh.util.concatenate(meshes).export(path)
    return path
