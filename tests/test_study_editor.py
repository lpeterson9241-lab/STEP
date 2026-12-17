import json
import os
from pathlib import Path
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication
from optical_studio.study_editor import StudyEditor, FIELDS
from optical_studio.template_library import tma_compact
from optical_studio.physical_lab import study
from dataclasses import replace, asdict


@pytest.fixture
def editor():
    app = QApplication.instance() or QApplication([])
    w = StudyEditor(None, tma_compact())
    yield w
    w.close()


def test_fields(editor):
    assert set(editor.controls) == set(editor.defaults) == set(FIELDS)
    assert all(w.text() for w in editor.notes.values())
    c = editor.controls
    assert not c["epsilon"].isEnabled()
    c["basis"].setCurrentIndex(2)
    c["epsilon"].setText("0.35")
    assert editor.config["epsilon"] == 0.35
    c["basis"].setCurrentIndex(0)
    assert editor.config["epsilon"] == 0
    assert not c["radius"].isEnabled()
    assert not c["seed"].isEnabled()
    c["scatter_fraction"].setText("0.01")
    assert c["seed"].isEnabled()
    c["scatter_model"].setCurrentIndex(1)
    assert not c["sigma_mrad"].isEnabled()
    c["ghosts"].setCurrentIndex(1)
    assert not c["detector_reflection"].isEnabled()


def test_validity(editor):
    for k, v in [
        ("field_xy_deg", "1"),
        ("pixels", 12),
        ("pupil_samples", 18),
        ("wavelength_um", "nan"),
        ("order", 11),
        ("entrance_obscuration_mm", 30),
    ]:
        editor.controls[k].setText(str(v))
        assert not editor.run.isEnabled()
        editor.load({})
    for cfg in [
        dict(polarization="linear"),
        dict(ghosts="true"),
        dict(random_field=1),
        dict(pupil_samples=257, convergence=True),
    ]:
        with pytest.raises(ValueError):
            editor.load(cfg)
    assert editor.run.isEnabled()


def test_study_round_trip(editor, tmp_path):
    editor.load(
        json.loads(
            (Path(__file__).parents[1] / "examples/physical_study.json").read_text()
        )
    )
    data = editor.config.copy()
    editor.load(json.loads(json.dumps(data)))
    assert data == editor.config
    settings = replace(editor.base, **{k: data.pop(k) for k in asdict(editor.base)})
    result = study(tma_compact(), settings, tmp_path, **data)
    assert len(result["branches"]) == 6
