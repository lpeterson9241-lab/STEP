import numpy as np
import pytest
from pathlib import Path
from dataclasses import replace
from optical_studio.sweep_inputs import parse_list,new_output_folder
from optical_studio.preview_performance import preview_face_indices
from optical_studio.sweep_studio import case_count,case_plan,run_plan
from optical_studio.native_imaging import reference_telescope,project_imaging_defaults

@pytest.mark.parametrize('text,expected',[('0.55, 0.65, 0.85',[.55,.65,.85]),('−0.1, 0, 2e-3',[-.1,0,.002]),('1; 2;3',[1,2,3]),('1\n2\n3',[1,2,3])])
def test_numeric_lists(text,expected):
    assert parse_list(text)==expected

@pytest.mark.parametrize('text',['','1,','1,,2','1, nan','inf','1, bad'])
def test_bad_numeric_lists(text):
    with pytest.raises(ValueError):parse_list(text)

def test_quoted_categories():
    assert parse_list('nominal, "state, A"',['nominal','state, A'])==['nominal','state, A']
    with pytest.raises(ValueError):parse_list('unknown',['nominal'])

def test_output_folders(tmp_path):
    first=new_output_folder('A/B telescope',tmp_path/'outputs');second=new_output_folder('A/B telescope',tmp_path/'outputs')
    assert first!=second and first.parent==second.parent and first.is_dir() and second.is_dir()
    assert not list(first.iterdir()) and 'A_B_telescope' in first.name

def test_preview_sampling():
    assert np.array_equal(preview_face_indices(5),np.arange(5))
    a=preview_face_indices(100000,10);assert len(a)==4800 and a[0]==0 and a[-1]==99999 and np.all(np.diff(a)>0)
    assert len(preview_face_indices(0))==0

def test_count_and_auto_export(tmp_path):
    p=reference_telescope('paraboloid');base=replace(project_imaging_defaults(p),pupil_samples=33)
    plan={'axes':[{'path':'settings.wavelength_um','values':parse_list('0.55, 0.65')},{'path':'settings.focus_offset_mm','values':parse_list('0, 0.1')}],'response_formats':['h5','npy']}
    assert case_count(p,plan)==len(case_plan(p,plan))==4
    folder=new_output_folder(p.name,tmp_path);calls=[]
    rows=run_plan(p,plan,folder,base,progress=lambda i,n:calls.append((i,n)) or True)
    assert len(rows)==4 and all(r['status']=='ok' for r in rows)
    assert calls[0]==(0,4) and calls[-1]==(4,4)
    assert (folder/'sweep_metrics.csv').exists() and (folder/'responses/case_0004_prf.npy').exists()

# Optional real Qt regression: exercised on installations with PySide6 available.
def test_qt_selection_no_scene_rebuild(monkeypatch):
    import os
    os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
    pytest.importorskip('PySide6')
    from PySide6.QtWidgets import QApplication
    from optical_studio.gui import MainWindow
    app=QApplication.instance() or QApplication([])
    w=MainWindow();calls=[]
    monkeypatch.setattr(w.viewer,'redraw',lambda *a,**k:calls.append(1))
    for c in w.project.components[:4]:
        w.tree.setCurrentItem(w._tree_items[c.id]);app.processEvents()
    assert calls==[]
    assert w.selected_id==w.project.components[3].id
    w.close();app.processEvents()

def test_detailed_preview_budget():
    assert len(preview_face_indices(100000,10,detailed=True))==75000

def test_qt_worker_runs_outside_gui_thread():
    import os
    os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
    pytest.importorskip('PySide6')
    from PySide6.QtWidgets import QApplication,QWidget
    from PySide6.QtCore import QThread
    from optical_studio.background_job import run_job
    app=QApplication.instance() or QApplication([])
    parent=QWidget();gui_thread=QThread.currentThread()
    def job(tick):
        tick(0,1);result=QThread.currentThread()!=gui_thread;tick(1,1);return result
    assert run_job(parent,'Worker test',job) is True
