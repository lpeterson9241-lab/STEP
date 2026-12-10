from optical_studio.detector_config import DetectorLayout
import pytest

def test_layout():
    d=DetectorLayout(2048,1024,10,5)
    assert d.describe()['active_width_mm']==20.48
    assert d.describe()['active_height_mm']==5.12
    assert d.pixel_coordinates(0,0)==(1023.5,511.5)

def test_invalid():
    with pytest.raises(ValueError):DetectorLayout(0).validate()
