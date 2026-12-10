"""Qt worker dialog: solver never touches widgets; cancellation at case boundaries."""
from threading import Event
from PySide6.QtCore import QObject,QThread,Signal,Slot,Qt
from PySide6.QtWidgets import QDialog,QVBoxLayout,QLabel,QProgressBar,QPushButton
from .theme import DIALOG_STYLE

class Worker(QObject):
    progress=Signal(int,int)
    completed=Signal(object,object)
    def __init__(self,job,cancel):
        super().__init__();self.job=job;self.cancel=cancel
    @Slot()
    def run(self):
        def tick(i,n):
            self.progress.emit(i,n)
            return not self.cancel.is_set()
        try:result=self.job(tick)
        except Exception as e:self.completed.emit(None,str(e))
        else:self.completed.emit(result,None)

class JobDialog(QDialog):
    def __init__(self,parent,title,job,cancellable):
        super().__init__(parent);self.setStyleSheet(DIALOG_STYLE);self.setWindowTitle(title);self.resize(520,145)
        self.finished_job=False;self.result_value=None;self.error=None;self.cancel=Event()
        layout=QVBoxLayout(self);self.label=QLabel('Preparing…');self.label.setWordWrap(True);layout.addWidget(self.label)
        self.bar=QProgressBar();self.bar.setRange(0,0);layout.addWidget(self.bar)
        self.stop=QPushButton('Cancel after current case');self.stop.setVisible(cancellable);self.stop.clicked.connect(self.request_cancel);layout.addWidget(self.stop)
        self.thread=QThread(self);self.worker=Worker(job,self.cancel);self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run);self.worker.progress.connect(self.update_progress,Qt.QueuedConnection)
        self.worker.completed.connect(self.complete,Qt.QueuedConnection);self.thread.finished.connect(self.worker.deleteLater)
        self.cancellable=cancellable
    def request_cancel(self):
        self.cancel.set();self.stop.setEnabled(False);self.label.setText('Stopping after the current case is saved…')
    def reject(self):
        if self.finished_job:super().reject()
        elif self.cancellable:self.request_cancel()
    @Slot(int,int)
    def update_progress(self,i,n):
        self.bar.setRange(0,n);self.bar.setValue(i)
        if not self.cancel.is_set():self.label.setText(f'{i}/{n} cases processed' + (f' — running case {i+1}' if i<n else ''))
    @Slot(object,object)
    def complete(self,result,error):
        self.result_value=result;self.error=error;self.finished_job=True;self.thread.quit();self.accept()


def run_job(parent,title,job,cancellable=True):
    dialog=JobDialog(parent,title,job,cancellable)
    dialog.thread.start();dialog.exec();dialog.thread.quit();dialog.thread.wait()
    if dialog.error is not None:raise RuntimeError(dialog.error)
    return dialog.result_value
