"""Expanded mechanical interchange and optical characterization dialogs."""
import json
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication,QDialog,QVBoxLayout,QHBoxLayout,QLabel,QComboBox,QTextEdit,QPushButton,QFileDialog,QMessageBox,QProgressDialog,QInputDialog)
from .model import component
from .geometry_exchange import MESH_EXT,SOLID_EXT,load_mesh,import_solid,save_project_bundle,export_mesh_project
from .sweep_studio import available_axes,case_plan,run_plan

from .theme import DIALOG_STYLE
from .sweep_editor import sweep_dialog


def attach_geometry(window):
    files,_=QFileDialog.getOpenFileNames(window,'Attach mechanical geometry','','Geometry (*.step *.stp *.iges *.igs *.brep *.stl *.obj *.ply *.glb *.gltf *.off)')
    if not files:return
    added=[];errors=[];parent=window.selected()
    for path in files:
        try:
            ext=Path(path).suffix.lower();c=component('cad',Path(path).stem);c.cad_file=str(Path(path).resolve())
            if ext in MESH_EXT:
                scale,ok=QInputDialog.getDouble(window,'Mesh units',f'{Path(path).name}: millimetres per source unit',1000. if ext in ('.glb','.gltf') else 1.,.000001,1000000.,6)
                if not ok:continue
                load_mesh(path,scale);c.metadata['mesh_scale_mm']=scale;c.metadata['geometry_role']='mechanical_mesh_only'
            else:
                shape=import_solid(path)
                if shape.isNull():raise ValueError('Empty geometry')
            if parent is not None and parent.kind=='assembly':c.parent_id=parent.id
            added.append(c)
        except Exception as e:errors.append(f'{path}: {e}')
    if added:
        window.project.components.extend(added);window.selected_id=added[0].id;window.refresh_tree();window.refresh_editor();window.refresh_view()
    if errors:QMessageBox.warning(window,'Some files failed','\n'.join(errors))


def bundle(window):
    folder=QFileDialog.getExistingDirectory(window,'Choose empty portable project directory')
    if folder:
        try:QMessageBox.information(window,'Bundle saved',str(save_project_bundle(window.project,folder)))
        except Exception as e:QMessageBox.critical(window,'Bundle failed',str(e))


def mesh_export(window):
    path,_=QFileDialog.getSaveFileName(window,'Export mechanical mesh','satellite.glb','GLB (*.glb);;STL (*.stl);;OBJ (*.obj);;PLY (*.ply)')
    if path:
        try:QMessageBox.information(window,'Mesh exported',str(export_mesh_project(window.active_project(),path)))
        except Exception as e:QMessageBox.critical(window,'Mesh export failed',str(e))


def preview_response(window):
    from .signature_exchange import load_response
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
    path,_=QFileDialog.getOpenFileName(window,'Open optical response','','Arrays (*.h5 *.hdf5 *.hdf *.npy *.npz *.csv *.txt *.dat)')
    if not path:return
    key='prf'
    if Path(path).suffix.lower() in ('.h5','.hdf5','.hdf','.npz'):
        key,ok=QInputDialog.getText(window,'Dataset','Dataset / array key',text='prf')
        if not ok:return
    try:a=load_response(path,key)
    except Exception as e:QMessageBox.critical(window,'Invalid intensity array',str(e));return
    dlg=QDialog(window);dlg.setStyleSheet(DIALOG_STYLE);dlg.setWindowTitle('Imported optical response');dlg.resize(720,610)
    layout=QVBoxLayout(dlg);label=QLabel(f'{Path(path).name} • {a.shape[0]} × {a.shape[1]} • normalized intensity preview; not a new native simulation');label.setWordWrap(True);layout.addWidget(label)
    fig=Figure(figsize=(6,5),layout='constrained');ax=fig.add_subplot(111);fig.colorbar(ax.imshow(a,origin='lower',cmap='magma'),ax=ax,label='Fraction of sum');layout.addWidget(FigureCanvasQTAgg(fig),1)
    btn=QPushButton('Close');btn.clicked.connect(dlg.accept);layout.addWidget(btn);dlg.exec()
