"""Graphical sweep authoring with optional JSON interchange; same numerical engine."""
import csv, io, json
from pathlib import Path
from PySide6.QtCore import Qt,QTimer,QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QApplication,QDialog,QVBoxLayout,QHBoxLayout,QLabel,QComboBox,QLineEdit,QTextEdit,QPushButton,QFileDialog,QMessageBox,QProgressDialog,QCheckBox,QTableWidget,QTableWidgetItem,QHeaderView,QTabWidget,QWidget)
from .theme import DIALOG_STYLE
from .sweep_studio import available_axes,case_count,run_plan,axis_values
from .native_imaging import project_imaging_defaults
from .readiness import check_path
from .sweep_inputs import parse_list,default_output_root,new_output_folder
from .background_job import run_job
from copy import deepcopy


def sweep_dialog(window):
    p=window.project
    if not check_path(p)[0] and not window.edit_optical_path():return
    if not check_path(p)[0]:return
    dlg=QDialog(window);dlg.setStyleSheet(DIALOG_STYLE);dlg.setWindowTitle('Sweep Studio — graphical optical characterization');dlg.resize(1180,690)
    layout=QVBoxLayout(dlg)
    intro=QLabel('Add any supported parameter, choose explicit values or a start/stop/steps range. Positions and rotations are absolute parent-local values (mm/degrees). Profiles are applied first. All cases are independent; at most 1000 cases.');intro.setWordWrap(True);layout.addWidget(intro)
    lookup={c.id:c for c in p.components}; paths=available_axes(p); base=project_imaging_defaults(p)
    names={'wavelength_um':'Wavelength (µm)','field_x_deg':'Field X (°)','field_y_deg':'Field Y (°)','focus_offset_mm':'Detector focus offset (mm)','pixel_pitch_um':'Pixel pitch (µm)','prf_pixels':'PRF side (odd pixels)','pupil_samples':'Pupil samples (odd side)','fft_padding':'FFT padding','entrance_diameter_mm':'Entrance diameter (mm; 0 = automatic)','entrance_obscuration_mm':'Central obscuration (mm)'}
    def label(path):
        if path=='profile':return 'Operating profile'
        a=path.split('.')
        if a[0]=='settings':return names.get(a[1],a[1])
        suffix='.'.join(a[2:]);return f'{lookup[a[1]].name} / {suffix}'
    def categorical(path):return path=='profile' or path.endswith('.material')
    def default(path):
        if path=='profile':return ['nominal',*p.metadata.get('operating_profiles',{})]
        if path.startswith('settings.'):
            key=path.split('.')[1];return [base.field_xy_deg[int(key=='field_y_deg')] if key.startswith('field_') else getattr(base,key) or 0]
        _,cid,key,*rest=path.split('.');c=lookup[cid]
        return [c.params[rest[0]] if key=='params' else getattr(c,key)['xyz'.index(rest[0])] if key in ('position','rotation') else c.material]
    def csv_text(values):
        f=io.StringIO();csv.writer(f).writerow(values);return f.getvalue().strip('\r\n')
    def parse_values(path,s):
        choices=(['nominal',*p.metadata.get('operating_profiles',{})] if path=='profile' else list(p.material_library)) if categorical(path) else None
        return parse_list(s,choices)
    header=QHBoxLayout();layout.addLayout(header);header.addWidget(QLabel('Strategy:'))
    strategy=QComboBox();strategy.addItem('Cartesian grid','grid');strategy.addItem('One at a time + baseline','one_at_a_time');header.addWidget(strategy)
    header.addWidget(QLabel('Response exports:'));formats={}
    for f in ('h5','npy','npz','csv'):
        w=QCheckBox(f.upper());w.setChecked(f in ('h5','npy'));formats[f]=w;header.addWidget(w)
    from .help_gui import show_notes
    help_button=QPushButton('Sweep help…');header.addWidget(help_button)
    help_button.clicked.connect(lambda:show_notes(dlg,'Sweep Studio'))
    header.addStretch()
    tabs=QTabWidget();layout.addWidget(tabs,1);graph=QWidget();g=QVBoxLayout(graph);tabs.addTab(graph,'Parameter table')
    addbar=QHBoxLayout();g.addLayout(addbar);combo=QComboBox()
    for path in paths:combo.addItem(label(path),path)
    combo.setMinimumContentsLength(30);addbar.addWidget(combo,1)
    addbtn=QPushButton('Add selected axis');removebtn=QPushButton('Remove selected row');addbar.addWidget(addbtn);addbar.addWidget(removebtn)
    table=QTableWidget(0,6);table.setHorizontalHeaderLabels(['Parameter','Mode','Values (comma-separated)','Start','Stop','Steps']);table.setSelectionBehavior(QTableWidget.SelectRows);table.horizontalHeader().setSectionResizeMode(0,QHeaderView.Interactive);table.setColumnWidth(0,285);table.horizontalHeader().setSectionResizeMode(2,QHeaderView.Stretch)
    for j in (1,3,4,5):table.setColumnWidth(j,95)
    g.addWidget(table,1)
    hint=QLabel('Select a row to see allowed material/profile labels. Numeric ranges include both endpoints. Type or paste comma-separated values directly; scientific notation and negative values are accepted.');hint.setWordWrap(True);g.addWidget(hint)
    advanced=QWidget();a=QVBoxLayout(advanced);tabs.addTab(advanced,'Advanced JSON');a.addWidget(QLabel('Advanced plan: use Apply JSON to table before returning to the table. Entering this tab copies the current table.'));editor=QTextEdit();a.addWidget(editor,1);sync=QHBoxLayout();a.addLayout(sync);from_table=QPushButton('Copy table to JSON');to_table=QPushButton('Apply JSON to table');sync.addWidget(from_table);sync.addWidget(to_table)
    outputbar=QHBoxLayout();layout.addLayout(outputbar);outputbar.addWidget(QLabel('Output root (new subfolder per run):'))
    root=QLineEdit(str(default_output_root()));outputbar.addWidget(root,1)
    browse=QPushButton('Browse…');outputbar.addWidget(browse)
    def choose_root():
        folder=QFileDialog.getExistingDirectory(dlg,'Choose output parent folder',root.text())
        if folder:root.setText(folder)
    browse.clicked.connect(choose_root)
    last={'path':None}
    open_output=QPushButton('Open latest output');open_output.setEnabled(False);outputbar.addWidget(open_output)
    open_output.clicked.connect(lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(last['path']))) if last['path'] else None)
    status=QLabel();status.setWordWrap(True);layout.addWidget(status)
    timer=QTimer(dlg);timer.setSingleShot(True);timer.setInterval(120)
    def schedule(*_):timer.start()
    bar=QHBoxLayout();layout.addLayout(bar)
    def plan_from_table():
        axes=[]
        for row in range(table.rowCount()):
            path=table.item(row,0).data(Qt.UserRole);mode=table.cellWidget(row,1).currentData()
            get=lambda j:table.cellWidget(row,j).text().strip()
            if mode=='range':axis={'path':path,'start':float(get(3)),'stop':float(get(4)),'steps':int(get(5))}
            else:axis={'path':path,'values':parse_values(path,get(2))}
            axes.append(axis)
        return {'strategy':strategy.currentData(),'axes':axes,'response_formats':[f for f,w in formats.items() if w.isChecked()]}
    def refresh(*_):
        try:
            plan=json.loads(editor.toPlainText()) if tabs.currentIndex()==1 else plan_from_table();count=case_count(p,plan);status.setText(f'{count} planned case(s) • Full HDF5 and metrics always saved; optional array copies add storage. Case-specific optical validity checked during execution.')
        except Exception as e:status.setText('Plan requires correction: '+str(e))
    timer.timeout.connect(refresh)
    def add_axis(axis):
        path=axis['path'];row=table.rowCount();table.insertRow(row);item=QTableWidgetItem(label(path));item.setData(Qt.UserRole,path);item.setFlags(item.flags() & ~Qt.ItemIsEditable);table.setItem(row,0,item)
        mode=QComboBox();mode.addItem('Values','values')
        if not categorical(path):mode.addItem('Range','range')
        mode.setCurrentIndex(max(0,mode.findData('values' if 'values' in axis else 'range')));table.setCellWidget(row,1,mode)
        v=axis_values(axis);items=[csv_text(axis.get('values',v)),str(axis.get('start',v[0])),str(axis.get('stop',v[-1])),str(axis.get('steps',len(v)))];
        for j,x in enumerate(items,2):
            field=QLineEdit(x);field.setToolTip(x);field.textChanged.connect(schedule);field.textChanged.connect(field.setToolTip)
            table.setCellWidget(row,j,field)
        def set_mode(*_):
            # Locate the current row after other rows are removed.
            r=next((i for i in range(table.rowCount()) if table.cellWidget(i,1) is mode),-1)
            if r<0:return
            for j in (2,3,4,5):
                it=table.cellWidget(r,j)
                if it is None:continue
                active=(j==2)==(mode.currentData()=='values')
                it.setEnabled(active)
            schedule()
        mode.currentIndexChanged.connect(set_mode);set_mode();table.setCurrentCell(row,0)
    def install_plan(plan):
        case_count(p,plan)
        # Validate category lists before modifying the table.
        for axis in plan.get('axes',[]):
            if categorical(axis['path']):parse_values(axis['path'],csv_text(axis_values(axis)))
        table.blockSignals(True);table.setRowCount(0)
        try:
            strategy.setCurrentIndex(strategy.findData(plan.get('strategy','grid')))
            for f,w in formats.items():w.setChecked(f in plan.get('response_formats',[]))
            for axis in plan.get('axes',[]):add_axis(axis)
        finally:table.blockSignals(False)
        editor.setPlainText(json.dumps(plan_from_table(),indent=2));refresh()
    def add():
        path=combo.currentData()
        if any(table.item(i,0).data(Qt.UserRole)==path for i in range(table.rowCount())):QMessageBox.warning(dlg,'Duplicate axis','This parameter is already in the table.');return
        table.blockSignals(True)
        try:add_axis({'path':path,'values':default(path)})
        finally:table.blockSignals(False)
        refresh()
    def remove():
        if table.currentRow()>=0:table.removeRow(table.currentRow());refresh()
    def selection():
        row=table.currentRow()
        if row<0:return
        item=table.item(row,0)
        if item is None:return
        path=item.data(Qt.UserRole)
        choices=['nominal',*p.metadata.get('operating_profiles',{})] if path=='profile' else list(p.material_library) if path.endswith('.material') else []
        hint.setText('Allowed labels: '+', '.join(choices) if choices else 'Numeric values use the units shown in the parameter label; positions mm, rotations degrees, prescription units as in the component editor.')
    def get_plan():
        plan=json.loads(editor.toPlainText()) if tabs.currentIndex()==1 else plan_from_table();case_count(p,plan);return plan
    def copy_json():
        try:plan=plan_from_table();case_count(p,plan);editor.setPlainText(json.dumps(plan,indent=2))
        except Exception as e:QMessageBox.warning(dlg,'Invalid table',str(e))
    def apply_json():
        try:install_plan(json.loads(editor.toPlainText()));tabs.setCurrentIndex(0)
        except Exception as e:QMessageBox.warning(dlg,'Invalid JSON',str(e))
    def validate():
        try:QMessageBox.information(dlg,'Sweep plan',f'{case_count(p,get_plan())} planned cases. Individual optical conditions are validated during execution.')
        except Exception as e:QMessageBox.warning(dlg,'Invalid plan',str(e))
    def save():
        try:plan=get_plan()
        except Exception as e:QMessageBox.warning(dlg,'Invalid plan',str(e));return
        file,_=QFileDialog.getSaveFileName(dlg,'Save sweep plan','sweep_plan.json','JSON (*.json)')
        if file:
            try:Path(file).write_text(json.dumps(plan,indent=2),encoding='utf-8')
            except Exception as e:QMessageBox.warning(dlg,'Save failed',str(e))
    def load():
        file,_=QFileDialog.getOpenFileName(dlg,'Load sweep plan','','JSON (*.json)')
        if file:
            try:install_plan(json.loads(Path(file).read_text(encoding='utf-8')));tabs.setCurrentIndex(0)
            except Exception as e:QMessageBox.warning(dlg,'Load failed',str(e))
    def run():
        try:plan=get_plan();count=case_count(p,plan)
        except Exception as e:QMessageBox.warning(dlg,'Invalid plan',str(e));return
        try:
            if not root.text().strip():raise ValueError('Output root cannot be empty')
            folder=new_output_folder(p.name,root.text().strip());last['path']=folder;open_output.setEnabled(True)
            snapshot=deepcopy(p)
            rows=run_job(dlg,'Optical sweep — '+folder.name,lambda tick:run_plan(snapshot,plan,folder,progress=tick))
            ok=sum(r['status']=='ok' for r in rows)
            QMessageBox.information(dlg,'Sweep results',f'{ok} successful, {len(rows)-ok} failed, {count-len(rows)} unprocessed.\n{folder}\nSee sweep_metrics.csv.')
        except Exception as e:QMessageBox.critical(dlg,'Sweep error',str(e))
    for name,fn in [('Validate',validate),('Load plan',load),('Save plan',save),('Run sweep',run),('Close',dlg.accept)]:
        btn=QPushButton(name);btn.clicked.connect(fn);bar.addWidget(btn)
    addbtn.clicked.connect(add);removebtn.clicked.connect(remove);table.currentCellChanged.connect(lambda *_:selection());table.itemChanged.connect(schedule);strategy.currentIndexChanged.connect(schedule)
    for w in formats.values():w.toggled.connect(schedule)
    from_table.clicked.connect(copy_json);to_table.clicked.connect(apply_json);editor.textChanged.connect(schedule)
    tabs.currentChanged.connect(lambda index:copy_json() if index==1 else refresh())
    install_plan({'strategy':'grid','axes':[{'path':'settings.wavelength_um','values':p.metadata['optical_sequence'].get('wavelengths_um',[.55])}],'response_formats':['h5','npy']})
    dlg.exec()
