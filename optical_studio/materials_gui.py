"""Independent materials and coating coupon analysis workspace."""
import json
from copy import deepcopy
from pathlib import Path
from .coating_optics import import_rii_yaml, spectral_study, export_study, validate_stack, complex_index
from .sweep_inputs import new_output_folder, parse_list


def open_materials_studio(main):
    from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QLineEdit,QTextEdit,QComboBox,QPushButton,QLabel,QFileDialog,QInputDialog,QMessageBox)
    from .catalog import import_spectral_csv, interpolate_nk
    from .surface_catalog import semantic_surfaces,semantic_key
    p=main.project; lib=p.material_library
    dlg=QDialog(main);dlg.setWindowTitle('Materials & Coating Studio');dlg.resize(920,760)
    layout=QVBoxLayout(dlg); form=QFormLayout();layout.addLayout(form)
    notice=QLabel('Independent planar coating analysis. Stored assignments are not applied by the native imaging engine. Use source-specific datasets; unknown extinction is not zero.');notice.setWordWrap(True);layout.addWidget(notice)
    material=QComboBox(); material.addItems(sorted(lib));form.addRow('Material dataset',material)
    w=QLineEdit('0.55');angles=QLineEdit('0, 15, 30');scales=QLineEdit('1');temp=QLineEdit();form.addRow('Wavelengths (µm)',w);form.addRow('Incidence angles (deg)',angles);form.addRow('Film thickness scales',scales);form.addRow('Temperature K (blank = source)',temp)
    name=QLineEdit('New coating study');form.addRow('Coating record name',name)
    stack=QTextEdit();stack.setPlainText(json.dumps({'source':'','substrate':'Fused silica','incident':'vacuum','layers':[]},indent=2));form.addRow('Stack JSON (incident side first; thickness_nm)',stack)
    component=main.selected(); surface=QComboBox();surface.addItems(semantic_surfaces(component) if component else []);form.addRow('Selected component surface',surface)
    output=QTextEdit();output.setReadOnly(True);layout.addWidget(output,1)
    state={'rows':None,'stack':None}
    def guarded(fn):
        def call():
            try:fn()
            except Exception as e: QMessageBox.warning(dlg,'Materials study',str(e))
        return call
    def import_data():
        path,_=QFileDialog.getOpenFileName(dlg,'Import source dataset','','Data (*.yml *.yaml *.csv)')
        if not path:return
        title,ok=QInputDialog.getText(dlg,'Dataset name','Unique source-specific name',text=Path(path).stem)
        if not ok:return
        if not title.strip() or title in lib:raise ValueError('Choose a new nonempty dataset name')
        if Path(path).suffix.lower()=='.csv':
            source,ok=QInputDialog.getText(dlg,'Provenance','Source citation / specimen information')
            if not ok:return
            rec=import_spectral_csv(path,title,source)
        else:rec=import_rii_yaml(path)
        lib[title]=rec;material.addItem(title);material.setCurrentText(title);output.setPlainText(json.dumps(rec,indent=2))
    def lossless_copy():
        rec=deepcopy(lib[material.currentText()])
        title,ok=QInputDialog.getText(dlg,'Lossless approximation','New unique name',text=material.currentText()+' — assumed lossless')
        if not ok:return
        if not title.strip() or title in lib:raise ValueError('Choose a unique name')
        if rec.get('spectral_constants'):raise ValueError('This record already contains measured extinction')
        reason,ok=QInputDialog.getText(dlg,'Approximation','Justification for assuming k=0')
        if not ok:return
        if not reason.strip():raise ValueError('Justification required')
        rec.update(assume_lossless=True,lossless_justification=reason,status='explicit_lossless_approximation')
        lib[title]=rec;material.addItem(title);material.setCurrentText(title)
    def inspect():
        rec=lib[material.currentText()]; vals=[]
        for v in numbers(w):
            n,k=interpolate_nk(rec,v);vals.append({'wavelength_um':v,'n':n,'k':k})
        output.setPlainText(json.dumps({'record':rec,'evaluated':vals},indent=2))
    def numbers(widget):return parse_list(widget.text())
    def calculate():
        state['rows']=None;state['stack']=None
        st=json.loads(stack.toPlainText());rows=spectral_study(st,lib,numbers(w),numbers(angles),numbers(scales),float(temp.text()) if temp.text().strip() else None)
        state.update(rows=rows,stack=st,library=deepcopy(lib));output.setPlainText(json.dumps(rows[:100],indent=2)+ ('\nPreview limited to 100 rows; export includes all.' if len(rows)>100 else ''))
    def save():
        st=validate_stack(json.loads(stack.toPlainText()),lib); title=name.text().strip()
        if not title:raise ValueError('Name required')
        if title in p.coating_library:raise ValueError('Choose a new name to preserve existing record')
        p.coating_library[title]={'source':st['source'],'film_stack':st,'status':'independent_coupon_analysis_only'}
        if component and surface.currentText():component.surface_properties.setdefault(semantic_key(surface.currentText()),{})['coating']=title
        output.setPlainText('Stored stack and surface assignment. Save project to persist. Native imaging remains ideal-amplitude.')
    def export():
        if state['rows'] is None:raise ValueError('Calculate first')
        folder=new_output_folder(p.name,kind='coating');export_study(folder,state['stack'],state['library'],state['rows']);output.append(str(folder))
    buttons=QHBoxLayout();layout.addLayout(buttons)
    for label,fn in [('Import dataset',import_data),('Lossless copy',lossless_copy),('Inspect n/k',inspect),('Calculate stack',calculate),('Save & assign stack',save),('Export study',export),('Close',dlg.accept)]:
        b=QPushButton(label);b.clicked.connect(guarded(fn));buttons.addWidget(b)
    dlg.exec()
