import launch_studio as launcher

def test_dependency_key_changes_when_requirements_change(tmp_path):
    a=tmp_path/'requirements.txt';a.write_text('numpy\n')
    b=tmp_path/'requirements-cad.txt';b.write_text('-r requirements.txt\ncadquery\n')
    initial=launcher.dependency_key(tmp_path,True)
    assert launcher.dependency_key(tmp_path,False)!=initial
    a.write_text('numpy>=2\n')
    assert launcher.dependency_key(tmp_path,True)!=initial

def test_repeat_launch_skips_pip(tmp_path,monkeypatch):
    import sys
    root=tmp_path/'project';root.mkdir();env=tmp_path/'env';env.mkdir()
    (root/'requirements.txt').write_text('numpy\n');(root/'requirements-cad.txt').write_text('-r requirements.txt\ncadquery\n')
    monkeypatch.setattr(launcher,'__file__',str(root/'launch_studio.py'))
    monkeypatch.setattr(sys,'prefix',str(env));monkeypatch.setattr(sys,'argv',['launch_studio.py','--cad'])
    monkeypatch.setattr(launcher.importlib.util,'find_spec',lambda name:True)
    calls=[];monkeypatch.setattr(launcher.subprocess,'check_call',lambda *a,**k:calls.append('pip'))
    monkeypatch.setattr(launcher.subprocess,'call',lambda *a,**k:0)
    assert launcher.main()==0 and launcher.main()==0
    assert calls==['pip']
    monkeypatch.setattr(sys,'argv',['launch_studio.py','--cad','--repair'])
    launcher.main();assert calls==['pip','pip']
