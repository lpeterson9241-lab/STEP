"""Native imaging dialogs, using the same solver as the headless CLI."""
from __future__ import annotations
from dataclasses import replace
from pathlib import Path
import json
import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication,QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QLabel,QLineEdit,
    QSpinBox,QDoubleSpinBox,QComboBox,QCheckBox,QPushButton,QFileDialog,QMessageBox,QTextEdit,QTabWidget,QProgressDialog,QDialogButtonBox)
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from .native_imaging import (project_imaging_defaults,simulate,sweep,export_result,image_scene,simulation_signature)
from .imaging_plots import plot_result
from .upgrade_gui import DIALOG_STYLE
from .signature_exchange import export_responses,load_response
from .sweep_inputs import parse_list,new_output_folder
from .background_job import run_job
from copy import deepcopy


def configure_imaging(window):
    """Configure without editing the assembly; sweeps use the saved explicit path."""
    p=window.project
    from .readiness import check_path,chief_preflight
    ok,reason=check_path(p)
    if not ok:
        # Open the editor directly rather than showing an unhelpful modal rejection.
        if not window.edit_optical_path():return
        ok,reason=check_path(p)
        if not ok:
            QMessageBox.warning(window,'Optical path requires correction',reason);return
    try:
        active=window.active_project(); base=project_imaging_defaults(active)
    except Exception as exc:
        QMessageBox.critical(window,'Cannot configure imaging',str(exc));return
    dlg=QDialog(window);dlg.setStyleSheet(DIALOG_STYLE);dlg.setWindowTitle('Native imaging — sequential scalar optics');dlg.resize(710,650)
    outer=QVBoxLayout(dlg)
    if p.metadata.get('warning'):
        caution=QLabel('Template qualification: '+str(p.metadata['warning'])+' For a known focused test, open Templates → Native imaging reference. No prescription will be changed automatically.');caution.setWordWrap(True);outer.addWidget(caution)
    info=QLabel('Simulate the selected assembly/profile using analytic optical surfaces and the explicit light path. '
        'Supported mechanical objects block rays automatically unless excluded. No stray light, coating phase or calibrated radiometry. '
        'Field angles refer to entrance-local X/Y; focus offset is along detector-local +Z.');info.setWordWrap(True);outer.addWidget(info)
    form=QFormLayout();outer.addLayout(form)
    from .native_inputs import native_plan
    from .sweep_studio import run_plan,apply_case
    seq=p.metadata['optical_sequence']
    entries={}
    def entry(key,label,value):
        w=QLineEdit(str(value));entries[key]=w;form.addRow(label,w);return w
    entry('wavelength_um','Wavelength(s) (µm)',base.wavelength_um)
    entry('field_x_deg','Field X angle(s) (degrees)',base.field_xy_deg[0])
    entry('field_y_deg','Field Y angle(s) (degrees)',base.field_xy_deg[1])
    entry('pupil_samples','Pupil sample grid(s), odd',base.pupil_samples)
    entry('fft_padding','FFT padding factor(s)',base.fft_padding)
    entry('pixel_pitch_um','Detector pixel pitch(es) (µm)',base.pixel_pitch_um)
    entry('prf_pixels','PRF crop side(s), odd',base.prf_pixels)
    sign=QComboBox();sign.addItem('Toward local −Z',-1);sign.addItem('Toward local +Z',1);sign.setCurrentIndex(sign.findData(base.launch_sign));form.addRow('Incident direction',sign)
    entry('entrance_diameter_mm','Entrance diameter(s) (mm; 0 = automatic)',base.entrance_diameter_mm or 0.)
    entry('entrance_obscuration_mm','Central obscuration diameter(s) (mm)',base.entrance_obscuration_mm)
    entry('focus_offset_mm','Detector focus offset(s) (mm)',base.focus_offset_mm)
    ideal=QCheckBox('Allow filters as ideal phase-neutral apertures');ideal.setChecked(base.allow_ideal_filter);form.addRow(ideal)
    saved_lists=QPushButton('Use saved wavelength / field axis values (Cartesian grid)');form.addRow(saved_lists)
    def load_lists():
        fields=seq.get('field_angles_deg',[base.field_xy_deg]);waves=seq.get('wavelengths_um',[base.wavelength_um])
        entries['wavelength_um'].setText(', '.join(map(str,waves)))
        entries['field_x_deg'].setText(', '.join(map(str,dict.fromkeys(f[0] for f in fields))))
        entries['field_y_deg'].setText(', '.join(map(str,dict.fromkeys(f[1] for f in fields))))
    saved_lists.clicked.connect(load_lists)
    all_profiles=QCheckBox('Include nominal and all named operating profiles');form.addRow(all_profiles)
    text=QLabel();text.setWordWrap(True);outer.addWidget(text)
    def plan():
        b=replace(base,launch_sign=sign.currentData(),allow_ideal_filter=ideal.isChecked())
        profiles=['nominal',*p.metadata.get('operating_profiles',{})] if all_profiles.isChecked() else [window.active_profile_name or 'nominal']
        return b,*native_plan(b,{k:w.text() for k,w in entries.items()},profiles=profiles)
    def update_count():
        try:
            _,_,n=plan();text.setText(f'{n} Cartesian cases. Comma-separated lists supported. Single case/check uses first value on each axis. Automatic outputs.');many.setEnabled(True);single.setEnabled(True);preflight.setEnabled(True)
        except Exception as e:text.setText(str(e));many.setEnabled(False);single.setEnabled(False);preflight.setEnabled(False)
    buttons=QHBoxLayout();outer.addLayout(buttons)
    preflight=QPushButton('Check optical path');buttons.addWidget(preflight);single=QPushButton('Run single imaging case');many=QPushButton('Run and export sweep');close=QPushButton('Close');buttons.addWidget(single);buttons.addWidget(many);buttons.addWidget(close);close.clicked.connect(dlg.reject)
    def settings():
        b,pl,_=plan();changes={a['path']:a['values'][0] for a in pl['axes'] if a['path']!='profile'}
        return apply_case(active,b,changes)[1]
    for w in entries.values():w.textChanged.connect(update_count)
    all_profiles.toggled.connect(update_count);update_count()
    edit_path=QPushButton('Edit optical path…');outer.addWidget(edit_path)
    edit_path.clicked.connect(lambda:dlg.done(2))
    from .help_gui import show_notes
    notes=QPushButton('Imaging help…');outer.addWidget(notes)
    notes.clicked.connect(lambda:show_notes(dlg,'Native imaging settings'))
    def check():
        try:
            labels=chief_preflight(active,settings())
            QMessageBox.information(dlg,'Chief-ray preflight passed','Reference chief ray reaches the detector through:\n'+'\n'.join(labels)+'\nFull pupil, focus and diffraction checks occur during imaging.')
        except Exception as exc:QMessageBox.warning(dlg,'Chief-ray preflight failed',str(exc))
    preflight.clicked.connect(check)
    def run():
        try: s=settings()
        except Exception as exc: QMessageBox.critical(dlg,'Invalid settings',str(exc));return
        try:
            snapshot=deepcopy(active)
            result=run_job(dlg,'Native optical imaging',lambda tick:simulate(snapshot,s),cancellable=False)
        except Exception as exc:
            QMessageBox.critical(dlg,'Native optical solve failed',str(exc));return
        window.native_result=result;window.native_project=active
        # Offset cases have a different actual detector plane; do not overlay on nominal CAD.
        if s.focus_offset_mm==0:
            overlay={**result['rays'],**result.get('blocked_rays',{})}
            window.loaded_results={'rays':overlay,'detector':None,'native_signature':result['simulation_project_sha256']}
            window.results_geometry_signature=result['geometry_sha256'];window.rays_toggle.setEnabled(bool(result['rays']));window.rays_toggle.setChecked(bool(result['rays']));window.viewer.external_rays=overlay;window.refresh_view()
        else:
            window.loaded_results=None;window.results_geometry_signature=None;window.viewer.external_rays={};window.rays_toggle.setChecked(False);window.rays_toggle.setEnabled(False);window.refresh_view()
        dlg.accept();show_native_result(window,result,active)
    def run_sweep():
        try:
            b,pl,_=plan();folder=new_output_folder(p.name);snapshot=deepcopy(p)
            rows=run_job(dlg,'Optical sweep — '+folder.name,lambda tick:run_plan(snapshot,pl,folder,base=b,progress=tick))
            from .field_batch import show_batch
            show_batch(dlg,folder,rows)
        except Exception as exc: QMessageBox.critical(dlg,'Sweep failed',str(exc))
    single.clicked.connect(run);many.clicked.connect(run_sweep)
    if dlg.exec()==2 and window.edit_optical_path():
        configure_imaging(window)


def show_native_result(window,result,project=None):
    if result is None:
        QMessageBox.information(window,'No current native result','Run an imaging case first.');return
    dlg=QDialog(window);dlg.setStyleSheet(DIALOG_STYLE);dlg.setWindowTitle('Native optical analysis — '+result['project_name']);dlg.resize(1050,820)
    outer=QVBoxLayout(dlg);m=result['metrics'];s=result['settings']
    info=QLabel(f"λ = {s['wavelength_um']:g} µm | field {s['field_xy_deg']}° | RMS spot {m['geometric_rms_spot_um']:.4g} µm | RMS OPD {m['wavefront_rms_waves_piston_removed']:.4g} waves | same-pupil relative peak {m['relative_peak_same_pupil']:.4f} | PRF crop {m['prf_crop_energy_fraction']:.1%}")
    info.setWordWrap(True);outer.addWidget(info)
    # Lazy draw: plot only the selected result, rather than creating eight large canvases.
    chooser=QComboBox();chooser.addItems(['PSF','PSF log','PRF','Wavefront','Zernike fit','Pupil','Spot','MTF','Detector MTF','Encircled energy','Scene image']);outer.addWidget(chooser)
    fig=Figure(figsize=(8,5),layout='constrained');canvas=FigureCanvasQTAgg(fig);outer.addWidget(NavigationToolbar2QT(canvas,dlg));outer.addWidget(canvas,1)
    scene_state={'data':None}
    def redraw():
        if chooser.currentText()=='Scene image':
            fig.clear();ax=fig.add_subplot(111)
            if scene_state['data'] is not None:ax.imshow(scene_state['data'],cmap='gray',origin='lower');ax.set_title('Local incoherent imaging approximation')
            else:ax.text(.5,.5,'Load a detector-grid scene to simulate.',ha='center',va='center',transform=ax.transAxes);ax.axis('off')
        else:plot_result(result,chooser.currentText(),fig)
        canvas.draw_idle()
    chooser.currentIndexChanged.connect(redraw);redraw()
    summary=QTextEdit();summary.setReadOnly(True);summary.setMaximumHeight(150);summary.setPlainText('MODEL LIMITATIONS\n'+'\n'.join(result['warnings'])+'\n\nMETRICS\n'+json.dumps(m,indent=2)+'\n\nSURFACE TRACE\n'+json.dumps(result['stages'],indent=2));outer.addWidget(summary)
    buttons=QHBoxLayout();outer.addLayout(buttons)
    export=QPushButton('Export full HDF5');responses=QPushButton('Export response arrays…');buttons.addWidget(responses);load=QPushButton('Simulate local scene…');save=QPushButton('Save scene NPY…');close=QPushButton('Close');buttons.addWidget(export);buttons.addWidget(load);buttons.addWidget(save);buttons.addWidget(close);close.clicked.connect(dlg.accept);save.setEnabled(False)
    def export_data():
        try:
            folder=new_output_folder(result['project_name'],kind='result')
            path=export_result(result,folder)
            if project is not None:project.save(Path(folder)/'source_project.json')
            QMessageBox.information(dlg,'Export complete',str(path))
        except Exception as exc:QMessageBox.critical(dlg,'Export failed',str(exc))
    def export_arrays():
        try:
            folder=new_output_folder(result['project_name'],kind='responses')
            export_responses(result,folder)
            QMessageBox.information(dlg,'Export complete','Wrote physical PSF and PRF plus metadata to:\n'+str(folder))
        except Exception as exc:QMessageBox.critical(dlg,'Export failed',str(exc))
    responses.clicked.connect(export_arrays)
    zbutton=QPushButton('Export Zernike CSV/JSON');buttons.addWidget(zbutton)
    def export_zernike():
        try:
            from .wavefront_fit import export_fit
            folder=new_output_folder(result['project_name'],kind='zernike');export_fit(result,folder,'signature')
            QMessageBox.information(dlg,'Zernike export',str(folder))
        except Exception as exc:QMessageBox.critical(dlg,'Export failed',str(exc))
    zbutton.clicked.connect(export_zernike)
    from .advanced_analysis import show_advanced
    advanced=QPushButton("Advanced wavefront…");buttons.addWidget(advanced);advanced.clicked.connect(lambda:show_advanced(dlg,result))
    def load_scene():
        path,_=QFileDialog.getOpenFileName(dlg,'Select local detector-grid scene','','Scene (*.npy *.png *.jpg *.jpeg *.tif *.tiff)')
        if not path:return
        try:
            if Path(path).suffix.lower()=='.npy':data=np.load(path,allow_pickle=False)
            else:
                from matplotlib.image import imread
                data=imread(path)
                if data.ndim==3:data=np.mean(data[:,:,:3],axis=2)
            scene_state['data']=image_scene(data,result);save.setEnabled(True);chooser.setCurrentText('Scene image');redraw()
        except Exception as exc:QMessageBox.critical(dlg,'Scene simulation failed',str(exc))
    def save_scene():
        path,_=QFileDialog.getSaveFileName(dlg,'Save simulated local scene','simulated_scene.npy','NumPy (*.npy)')
        if path:
            try:np.save(path,scene_state['data'])
            except Exception as exc:QMessageBox.critical(dlg,'Save failed',str(exc))
    export.clicked.connect(export_data);load.clicked.connect(load_scene);save.clicked.connect(save_scene);dlg.exec()
