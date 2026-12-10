"""Physical detector layout, independent of local optical response sampling."""
from dataclasses import dataclass, asdict
import math

@dataclass(frozen=True)
class DetectorLayout:
    columns: int = 2048
    rows: int = 1024
    pitch_x_um: float = 5.0
    pitch_y_um: float = 5.0

    def validate(self):
        if any(type(v) is not int or not 1 <= v <= 65536 for v in (self.columns,self.rows)):
            raise ValueError('Detector dimensions must be integers from 1 to 65536')
        if any(not math.isfinite(v) or v <= 0 for v in (self.pitch_x_um,self.pitch_y_um)):
            raise ValueError('Pixel pitches must be positive and finite')
        return self

    def describe(self):
        self.validate()
        return {**asdict(self),'active_width_mm':self.columns*self.pitch_x_um/1000,
                'active_height_mm':self.rows*self.pitch_y_um/1000,
                'axis_order':'yx','origin':'center of active rectangle'}

    def pixel_coordinates(self,x_mm,y_mm):
        self.validate()
        return (x_mm*1000/self.pitch_x_um+(self.columns-1)/2,
                y_mm*1000/self.pitch_y_um+(self.rows-1)/2)


def edit_detector(window):
    from PySide6.QtWidgets import QDialog,QFormLayout,QSpinBox,QDoubleSpinBox,QLabel,QDialogButtonBox
    from .upgrade_gui import DIALOG_STYLE
    p=window.project
    base=DetectorLayout(**p.metadata.get('detector_layout',{}))
    dlg=QDialog(window);dlg.setWindowTitle('Detector configuration');dlg.setStyleSheet(DIALOG_STYLE)
    form=QFormLayout(dlg); widgets=[]
    for name,value in asdict(base).items():
        w=QSpinBox() if name in ('columns','rows') else QDoubleSpinBox()
        if isinstance(w,QDoubleSpinBox):w.setDecimals(4);w.setRange(.0001,10000)
        else:w.setRange(1,65536)
        w.setValue(value);form.addRow(name.replace('_',' '),w);widgets.append(w)
    label=QLabel();label.setWordWrap(True);form.addRow(label)
    def layout():return DetectorLayout(*(w.value() for w in widgets))
    def update():
        d=layout().describe();label.setText(f"Active area: {d['active_width_mm']:.4g} × {d['active_height_mm']:.4g} mm. Layout metadata only; local PRF sampling is configured separately in Imaging.")
    for w in widgets:w.valueChanged.connect(update)
    update();buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel);form.addRow(buttons);buttons.accepted.connect(dlg.accept);buttons.rejected.connect(dlg.reject)
    if dlg.exec():p.metadata['detector_layout']=asdict(layout().validate())
