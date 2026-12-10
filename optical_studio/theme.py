"""Consistent Qt-owned widgets and message boxes; avoid macOS native palette mismatch."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor,QPalette
from PySide6.QtWidgets import QApplication

DIALOG_STYLE='''
QDialog,QMessageBox,QInputDialog,QProgressDialog,QFileDialog {background:#1c2b38;color:#eef6fa;}
QDialog QLabel,QMessageBox QLabel,QDialog QCheckBox,QDialog QRadioButton {color:#eef6fa;background:transparent;}
QLineEdit,QDoubleSpinBox,QSpinBox,QComboBox,QTextEdit,QPlainTextEdit,QListWidget,QTableWidget,QTreeView,QListView,QComboBox QAbstractItemView {background:#152531;color:#eef6fa;selection-background-color:#206a9b;selection-color:white;border:1px solid #456070;padding:3px;}
QHeaderView::section {background:#294254;color:#eef6fa;padding:5px;}
QPushButton {background:#294b60;color:white;padding:7px;border:1px solid #55768a;border-radius:3px;}
QPushButton:hover {background:#375b70;}
QPushButton:disabled {background:#28343b;color:#9caab3;}
QToolTip {background:#1c2b38;color:#eef6fa;border:1px solid #55768a;}
QTabWidget::pane {border:1px solid #456070;}
QTabBar::tab {background:#294254;color:#eef6fa;padding:7px;}
QTabBar::tab:selected {background:#206a9b;}
QProgressBar {background:#152531;color:#eef6fa;border:1px solid #456070;text-align:center;}
QProgressBar::chunk {background:#206a9b;}
'''

def configure_app(app):
    app.setStyle('Fusion')
    palette=QPalette()
    for role,value in {'Window':'#1c2b38','WindowText':'#eef6fa','Base':'#152531','AlternateBase':'#213542','Text':'#eef6fa','Button':'#294b60','ButtonText':'#ffffff','Highlight':'#206a9b','HighlightedText':'#ffffff','ToolTipBase':'#1c2b38','ToolTipText':'#eef6fa','Link':'#8bd1ff'}.items():
        palette.setColor(getattr(QPalette.ColorRole,role),QColor(value))
    for role in (QPalette.ColorRole.WindowText,QPalette.ColorRole.Text,QPalette.ColorRole.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled,role,QColor('#9caab3'))
    app.setPalette(palette)
    app.setStyleSheet(DIALOG_STYLE)


def use_qt_dialogs():
    attr=getattr(Qt.ApplicationAttribute,'AA_DontUseNativeDialogs',None)
    if attr is not None:QApplication.setAttribute(attr,True)
