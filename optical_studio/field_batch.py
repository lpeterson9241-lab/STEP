"""Independent field/wavelength cases with combined geometrical visualization."""
from pathlib import Path
import json
from .sweep_inputs import parse_list,new_output_folder
from .native_imaging import sweep,project_imaging_defaults

def parse_fields(text):
    fields=[parse_list(s) for s in text.strip().split(';')]
    if any(len(f)!=2 or any(abs(v)>=30 for v in f) for f in fields):raise ValueError('Enter X,Y pairs separated by semicolons, each angle within ±30 degrees')
    return fields

def run_fields(project,fields,wavelengths,folder,progress=None,sensor_preview=False):
    if not fields or not wavelengths or len(fields)*len(wavelengths)>1000:raise ValueError('Require 1–1000 cases')
    if any(w<=0 for w in wavelengths):raise ValueError('Positive wavelengths required')
    rows=sweep(project,project_imaging_defaults(project),folder,wavelengths=wavelengths,fields=fields,progress=progress)
    if sensor_preview:
        from .sensor_preview import build_preview
        from .detector_config import DetectorLayout
        build_preview(folder,rows,DetectorLayout(**project.metadata["detector_layout"]))
    return rows

def edit_obstructions(window):
    from PySide6.QtWidgets import QDialog,QVBoxLayout,QLabel,QCheckBox,QDialogButtonBox
    from .theme import DIALOG_STYLE
    from .obstructions import KINDS,opaque_ids
    dlg=QDialog(window);dlg.setWindowTitle('Opaque mechanical components');dlg.setStyleSheet(DIALOG_STYLE);lay=QVBoxLayout(dlg)
    label=QLabel('Supported mechanical components are opaque by default. Uncheck visualization-only objects. Imported CAD uses tessellated surfaces, not exact solids. No scattering.');label.setWordWrap(True);lay.addWidget(label)
    ids=opaque_ids(window.project);checks=[]
    for c in window.project.components:
        if c.kind in KINDS:
            box=QCheckBox(c.name);box.setChecked(c.id in ids);lay.addWidget(box);checks.append((c.id,box))
    buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel);lay.addWidget(buttons);buttons.accepted.connect(dlg.accept);buttons.rejected.connect(dlg.reject)
    if dlg.exec():window.project.metadata['transparent_component_ids']=[cid for cid,b in checks if not b.isChecked()]

def open_fields(window):
    from PySide6.QtWidgets import QDialog,QVBoxLayout,QFormLayout,QLineEdit,QLabel,QPushButton,QMessageBox,QCheckBox
    from .theme import DIALOG_STYLE
    from .background_job import run_job
    from copy import deepcopy
    from .readiness import check_path
    p=deepcopy(window.active_project());ok,reason=check_path(p)
    if not ok: QMessageBox.warning(window,'Optical path required',reason);return
    seq=p.metadata['optical_sequence'];dlg=QDialog(window);dlg.setWindowTitle('Field and wavelength batch');dlg.setStyleSheet(DIALOG_STYLE);lay=QVBoxLayout(dlg);form=QFormLayout();lay.addLayout(form)
    fields=QLineEdit('; '.join(', '.join(map(str,f)) for f in seq.get('field_angles_deg',[[0,0]])));waves=QLineEdit(', '.join(map(str,seq.get('wavelengths_um',[.55]))));form.addRow('Field X,Y pairs (deg)',fields);form.addRow('Wavelengths (µm)',waves)
    sensor=QCheckBox("Export equal-weight rectangular sensor preview (not radiometry)");sensor.setEnabled("detector_layout" in p.metadata);lay.addWidget(sensor)
    count=QLabel();lay.addWidget(count);button=QPushButton('Run batch and view rays');lay.addWidget(button)
    def values():
        f=parse_fields(fields.text());w=parse_list(waves.text());n=len(f)*len(w)
        if not 1<=n<=1000 or min(w)<=0:raise ValueError('Require positive wavelengths and 1–1000 cases')
        return f,w,n
    def update():
        try:count.setText(f'{values()[2]} independent cases; automatic outputs');button.setEnabled(True)
        except Exception as e:count.setText(str(e));button.setEnabled(False)
    def run():
        try:
            f,w,_=values();preview=sensor.isChecked();folder=new_output_folder(p.name,kind='fields');rows=run_job(dlg,'Field batch',lambda tick:run_fields(p,f,w,folder,tick,preview));show_batch(dlg,folder,rows)
        except Exception as e:QMessageBox.warning(dlg,'Batch error',str(e))
    fields.textChanged.connect(update);waves.textChanged.connect(update);button.clicked.connect(run);update();dlg.exec()

def show_batch(parent,folder,rows):
    from PySide6.QtWidgets import QDialog,QVBoxLayout,QLabel,QPushButton,QComboBox,QSpinBox,QHBoxLayout
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
    from .theme import DIALOG_STYLE
    from .ray_diagnostics import draw_batch
    dlg=QDialog(parent);dlg.setWindowTitle('Field batch — geometrical ray bundles');dlg.setStyleSheet(DIALOG_STYLE);dlg.resize(900,650);lay=QVBoxLayout(dlg)
    good=[r for r in rows if r['status']=='ok'];info=QLabel(f'{len(good)}/{len(rows)} successful. Combined mode uses first case geometry; select individual cases for changed assemblies.\n{folder}');info.setWordWrap(True);lay.addWidget(info)
    controls=QHBoxLayout();lay.addLayout(controls);chooser=QComboBox();chooser.addItem('Combined (first 20 successful cases)')
    for r in good:chooser.addItem(r['case_id'])
    controls.addWidget(chooser);controls.addWidget(QLabel('Rays per case'));count=QSpinBox();count.setRange(1,200);count.setValue(48);controls.addWidget(count)
    fig=Figure(layout='constrained');canvas=FigureCanvasQTAgg(fig);lay.addWidget(canvas,1)
    def redraw():
        draw_batch(fig,folder,rows,None if chooser.currentIndex()==0 else chooser.currentIndex()-1,count.value());canvas.draw_idle()
    chooser.currentIndexChanged.connect(redraw);count.valueChanged.connect(redraw);redraw()
    preview_path=Path(folder)/'sensor_preview.npy'
    if preview_path.exists():
        def preview():
            import numpy as np
            d=QDialog(dlg);d.setWindowTitle('Equal-weight sensor preview');l=QVBoxLayout(d);f=Figure();a=f.add_subplot(111);a.imshow(np.load(preview_path),origin='lower',cmap='inferno');l.addWidget(FigureCanvasQTAgg(f));d.resize(700,500);d.exec()
        b=QPushButton('Sensor preview');b.clicked.connect(preview);lay.addWidget(b)
    close=QPushButton('Close');close.clicked.connect(dlg.accept);lay.addWidget(close);dlg.exec()
