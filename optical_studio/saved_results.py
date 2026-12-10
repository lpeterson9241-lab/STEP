"""Reload original native result files without retracing or mutating the project."""
from pathlib import Path
import json

ARRAYS=('psf','prf','wavefront_waves','pupil_amplitude','mtf','frequency_lp_mm','spot_xy_mm')


def load_saved_result(path):
    import h5py
    path=Path(path)
    with h5py.File(path,'r') as h:
        if h.attrs.get('format')!='oss-native-optical-signature-v1':
            raise ValueError('Select a full native optical signature HDF5 file (not a response-only export).')
        result=json.loads(h.attrs['metadata_json'])
        if not isinstance(result,dict) or 'metrics' not in result or 'settings' not in result:
            raise ValueError('Missing native result metadata')
        for name in ARRAYS:
            if name not in h or not isinstance(h[name],h5py.Dataset):raise ValueError(f'Missing dataset: {name}')
            if h[name].size>8_500_000:raise ValueError(f'Dataset too large for native result viewer: {name}')
            result[name]=h[name][...]
        result['rays']={str(i):a for i,a in enumerate(h['rays_world_xyz_mm'][...])} if 'rays_world_xyz_mm' in h else {}
        result['blocked_rays']={k:v[...] for k,v in h['blocked_rays_world_xyz_mm'].items()} if 'blocked_rays_world_xyz_mm' in h else {}
    return result


def browse_saved_result(window):
    from PySide6.QtWidgets import QDialog,QVBoxLayout,QLabel,QComboBox,QPushButton,QTextEdit,QFileDialog,QMessageBox
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg,NavigationToolbar2QT
    from .imaging_plots import plot_result
    from .theme import DIALOG_STYLE
    path,_=QFileDialog.getOpenFileName(window,'Open previous native signature','','Full native signature (*.h5 *.hdf5)')
    if not path:return
    try:r=load_saved_result(path)
    except Exception as exc:QMessageBox.warning(window,'Cannot load native result',str(exc));return
    dlg=QDialog(window);dlg.setStyleSheet(DIALOG_STYLE);dlg.resize(1000,760);dlg.setWindowTitle('Saved native optical analysis — read only')
    layout=QVBoxLayout(dlg);info=QLabel(f"{Path(path).name} • {r.get('project_name','')} • No current project or ray overlay is modified");info.setWordWrap(True);layout.addWidget(info)
    chooser=QComboBox();chooser.addItems(['PSF','PSF log','PRF','Wavefront','Zernike fit','Pupil','Spot','MTF','Detector MTF','Encircled energy']);layout.addWidget(chooser)
    fig=Figure(figsize=(8,5),layout='constrained');canvas=FigureCanvasQTAgg(fig);layout.addWidget(NavigationToolbar2QT(canvas,dlg));layout.addWidget(canvas,1)
    def draw():
        try:plot_result(r,chooser.currentText(),fig);canvas.draw_idle()
        except Exception as exc:QMessageBox.warning(dlg,'Plot failed',str(exc))
    chooser.currentIndexChanged.connect(draw);draw()
    metadata=QTextEdit();metadata.setReadOnly(True);metadata.setMaximumHeight(175);metadata.setPlainText(json.dumps({k:r.get(k) for k in ('settings','metrics','warnings','stages')},indent=2));layout.addWidget(metadata)
    from .advanced_analysis import show_advanced
    advanced=QPushButton('Advanced wavefront…');advanced.clicked.connect(lambda:show_advanced(dlg,r));layout.addWidget(advanced)
    close=QPushButton('Close');close.clicked.connect(dlg.accept);layout.addWidget(close);dlg.exec()
