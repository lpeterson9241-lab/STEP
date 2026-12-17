import numpy as np
import pytest
from dataclasses import replace
from scipy.special import j1
from optical_studio.pupil_lab import modes, huygens
from optical_studio.secondary_light import fresnel, scatter
from optical_studio.physical_lab import study
from optical_studio.template_library import tma_enclosed
from optical_studio.native_imaging import (
    reference_telescope,
    project_imaging_defaults,
    ImagingSettings,
)
from optical_studio.model import component, Project
from optical_studio.catalog import refractive_index


@pytest.mark.parametrize("kind", ["actual", "disk", "annular"])
def test_modes(kind):
    y, x = np.mgrid[-1:1:51j, -1:1:51j]
    z = 0.3 * x - 0.12 * y + 0.1 * (x * x + y * y)
    a = (1 + 0.4 * x) * (abs(y) > 0.07)
    fit, m = modes(z, a, 4, kind, 0.3 if kind == "annular" else 0)
    assert fit["residual_rms"] < 1e-13
    T = m["seed_to_orthogonal"]
    assert np.allclose(T.T @ m["seed_gram"] @ T, np.eye(len(T)))
    if kind == "actual":
        assert m["mask"][0, 0]
        assert fit["samples"] == np.count_nonzero(a)


def test_airy():
    x, y = np.mgrid[-1:1:101j, -1:1:101j]
    xy = np.column_stack((x.ravel(), y.ravel()))
    xy = xy[np.linalg.norm(xy, axis=1) <= 1]
    a = np.linspace(-0.05, 0.05, 21)
    n = len(xy)
    im = (
        abs(
            huygens(
                xy, 100.0, np.zeros(n), np.ones(n) * 0.0004, np.ones((n, 1)), 0.00055, a
            )[10, :, 0]
        )
        ** 2
    )
    u = 2 * np.pi * a[11:] / 0.055
    assert np.max(abs(im[11:] / im[10] - (2 * j1(u) / u) ** 2)) < 0.003


def test_brewster_and_tir():
    s, p, t, u = fresnel(1, 1.5, np.cos(np.arctan(1.5)))
    assert abs(p) < 1e-12 and abs(s) ** 2 + t * t == pytest.approx(1)
    assert abs(fresnel(1.5, 1, 0.25)[0]) == pytest.approx(1)


def test_diffuse():
    d = np.tile([0.0, 0.0, 1.0], (20000, 1))
    v = scatter(d, d, np.random.default_rng(0), "lambertian", 0.01)
    assert np.mean(v[:, 2]) == pytest.approx(2 / 3, abs=0.01)
    assert np.allclose(np.linalg.norm(v, axis=1), 1)


def test_plate(tmp_path):
    p = Project(name="Plate")
    l = component(
        "lens",
        "Glass",
        (0, 0, 0),
        diameter=12.0,
        front_radius=0.0,
        back_radius=0.0,
        center_thickness=2.0,
    )
    l.material = "Fused silica"
    p.components = [
        component("aperture", "Stop", (0, 0, -10), diameter=8.0),
        l,
        component("detector", "Sensor", (0, 0, 100), diameter=20.0),
    ]
    p.metadata["optical_sequence"] = {
        "component_ids": [c.id for c in p.components],
        "wavelengths_um": [0.55],
        "field_angles_deg": [[0.0, 0.0]],
        "stop_component_id": p.components[0].id,
    }
    r = study(p, ImagingSettings(launch_sign=1, pupil_samples=33), tmp_path, pixels=5)
    n = refractive_index(p.material_library[l.material], 0.55)
    R = ((n - 1) / (n + 1)) ** 2
    assert r["active_specular_fraction"] == pytest.approx((1 - R) ** 2)
    assert r["branches"][0]["incident_fraction"] == pytest.approx((1 - R) ** 2 * R**2)


def test_scattering(tmp_path):
    p = tma_enclosed()
    r = study(
        p,
        replace(project_imaging_defaults(p), pupil_samples=33),
        tmp_path,
        pixels=5,
        scatter_fraction=0.01,
        detector_reflection=0.04,
        repeats=2,
        convergence=True,
    )
    assert r["active_specular_fraction"] == pytest.approx(0.99**3)
    assert len(r["branches"]) == 6
    assert (
        0
        < sum(
            b["incident_fraction"]
            for b in r["branches"]
            if b["name"].startswith("scatter")
        )
        <= 0.03
    )
    assert r["prf_total_variation"] < 0.05


def test_coated(tmp_path):
    p = reference_telescope("paraboloid")
    p.material_library["Fused silica"]["assume_lossless"] = True
    p.coating_library["glass"] = {
        "film_stack": dict(source="test", substrate="Fused silica", layers=[])
    }
    p.components[1].surface_properties["semantic:optical_front"] = {"coating": "glass"}
    r = study(
        p, replace(project_imaging_defaults(p), pupil_samples=33), tmp_path, pixels=5
    )
    assert 0.03 < r["active_specular_fraction"] < 0.04


def test_ar():
    from optical_studio.secondary_light import film_pair

    for n, m in [(1, 1.5), (1.5, 1)]:
        layers = [(np.sqrt(1.5), 550 / (4 * np.sqrt(1.5)))]
        for amp in film_pair(n, m, np.array([1.0]), layers, 0.55, True):
            assert abs(amp[0]) < 1e-10
        for amp in film_pair(n, m, np.array([1.0]), layers, 0.55, False):
            assert abs(amp[0]) == pytest.approx(1.0)


def test_small_detector(tmp_path):
    p = tma_enclosed()
    p.components[4].params["diameter"] = 0.001
    r = study(
        p, replace(project_imaging_defaults(p), pupil_samples=33), tmp_path, pixels=5
    )
    assert r["native"]["active_hits"] < r["native"]["plane_hits"]
    assert 0 < r["active_fraction_of_roi"] < 1


def test_design(tmp_path):
    from optical_studio.design_study import design

    p = tma_enclosed()
    before = p.components[4].position.copy()
    r = design(
        p,
        tmp_path,
        [dict(index=4, key="position", axis=2, min=151, max=155, sigma=0.001)],
        iterations=4,
        trials=2,
    )
    assert p.components[4].position == before
    assert len(r["trials"]) == 2 and r["final_um"][0] <= r["initial_um"][0]
