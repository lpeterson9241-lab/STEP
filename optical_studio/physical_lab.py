"""Independent physical studies for an explicit native imaging path."""

import csv, json
from dataclasses import replace, asdict
from pathlib import Path
import numpy as np
from .native_imaging import simulate, project_imaging_defaults
from .pupil_lab import modes, huygens
from .secondary_light import mirror_tables, trace

DEFAULTS = dict(
    order=5,
    basis="actual",
    epsilon=0.0,
    radius=1.0,
    weighted=True,
    polarization="unpolarized",
    scatter_model="gaussian",
    scatter_fraction=0.0,
    sigma_mrad=2.0,
    detector_reflection=0.0,
    repeats=4,
    seed=7,
    pixels=15,
    subpixels=3,
    ghosts=True,
    convergence=False,
    auto_sampling=True,
)


def study(project, settings, folder, progress=None, **overrides):
    if set(overrides) - DEFAULTS.keys():
        raise ValueError("Unknown options " + str(set(overrides) - DEFAULTS.keys()))
    o = {**DEFAULTS, **overrides}
    if not (
        0 <= o["scatter_fraction"] <= 1
        and 0 <= o["detector_reflection"] < 1
        and 0 < o["sigma_mrad"] <= 500
        and o["scatter_model"] in ("gaussian", "lambertian")
        and 1 <= o["repeats"] <= 256
        and 3 <= o["pixels"] <= 257
        and 1 <= o["subpixels"] <= 31
        and all(type(o[k]) is int for k in ("pixels", "subpixels", "repeats", "seed"))
        and o["pixels"] % 2
        and o["subpixels"] % 2
    ):
        raise ValueError(
            "Check scatter, reflection, repeat count or odd sampling dimensions"
        )
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    if any(folder.iterdir()):
        raise ValueError("Use an empty output directory")
    cap = {}
    r = simulate(project, settings, capture=cap)
    met = r["metrics"]
    lam = settings.wavelength_um * 0.001
    fit, maps = modes(
        r["wavefront_waves"],
        r["pupil_amplitude"],
        **{k: o[k] for k in ("order", "basis", "epsilon", "radius", "weighted")},
    )
    tables, names = mirror_tables(project, cap, settings.wavelength_um)
    E = trace(project, cap, settings, o, tables)
    ray_power = np.sum(abs(E) ** 2, axis=(1, 2)) / cap["launched"]
    pitch = settings.pixel_pitch_um * 0.001
    L = cap["distance"]
    xy = cap["xy"]
    n = o["pixels"]
    sub = o["subpixels"]
    nyquist = lam * L / (2 * np.ptp(xy, axis=0).max())
    if o["auto_sampling"]:
        sub = max(sub, int(np.ceil(pitch / nyquist)) | 1)
    if n * sub > 2048 or (n * sub) ** 2 * len(xy) > 500_000_000:
        raise ValueError(
            "Direct sum exceeds 500M pairs or 2048 samples per side. Reduce ROI pixels or pupil samples"
        )
    axis = (np.arange(n * sub) - n * sub // 2) * pitch / sub
    fields = E.reshape(len(E), -1) * cap["density"][:, None]
    U = huygens(xy, L, cap["opd"], cap["area"], fields, lam, axis, progress)
    U = U.reshape(n * sub, n * sub, -1, 3) @ cap["surfaces"][-1].transform[:3, :3]
    intensity = np.sum(abs(U) ** 2, axis=(2, 3))
    X, Y = U[..., 0], U[..., 1]
    stokes = np.stack(
        [
            np.sum(abs(X) ** 2 + abs(Y) ** 2, axis=-1),
            np.sum(abs(X) ** 2 - abs(Y) ** 2, axis=-1),
            2 * np.sum((X * Y.conj()).real, axis=-1),
            -2 * np.sum((X * Y.conj()).imag, axis=-1),
        ]
    )
    detector = cap["surfaces"][-1]
    layout = project.metadata.get("detector_layout")

    def active(points):
        good = np.linalg.norm(points, axis=-1) <= detector.diameter / 2
        if layout:
            good &= np.all(
                abs(points)
                <= np.array(
                    [
                        layout["columns"] * layout["pitch_x_um"],
                        layout["rows"] * layout["pitch_y_um"],
                    ]
                )
                / 2000,
                axis=-1,
            )
        return good

    local = np.stack(np.meshgrid(axis, axis), axis=-1) + cap["chief"]
    captured = active(local)

    def bin_pixels(data):
        return data.reshape(n, sub, n, sub).sum(axis=(1, 3))

    raw = bin_pixels(intensity)
    if not np.isfinite(raw.sum()) or raw.sum() <= 0:
        raise ValueError("No coherent signal in ROI")
    # Relative distribution only. A finite quadrature window cannot establish absolute energy.
    planes = dict(
        **maps,
        axis_mm=axis,
        stokes=stokes,
        psf=intensity / intensity.sum(),
        prf=raw / raw.sum(),
        active_prf=bin_pixels(intensity * captured) / raw.sum(),
        active_mask=captured,
    )
    warnings = ["FFT baseline: " + v for v in r["warnings"]]
    for i, surface in enumerate(cap["surfaces"]):
        if surface.interaction in ("reflect", "refract") and i not in tables:
            warnings.append(
                surface.label
                + (
                    ": ideal mirror"
                    if surface.interaction == "reflect"
                    else ": bare dielectric interface"
                )
            )
    warnings.append(
        "Directed ghosts and single mirror scatter only. Opaque mechanical hits terminate. No wall BRDF."
    )
    warnings.append(
        "Lens extinction defaults to zero when k is absent. Detector return uses user power reflectivity."
    )
    warnings.append(
        "Native warnings above refer to FFT baseline. Direct PSF/PRF normalized within ROI only."
    )
    if pitch / sub > nyquist:
        warnings.append("Direct image undersampled")
    if np.max(abs(axis)) * np.sqrt(np.median(cap["area"])) / (lam * L) > 0.45:
        warnings.append(
            "ROI may alias pupil quadrature. Increase pupil samples or reduce window."
        )
    if (
        intensity[[0, -1]].max() > intensity.max() * 0.01
        or intensity[:, [0, -1]].max() > intensity.max() * 0.01
    ):
        warnings.append("Image edge exceeds 1% of peak. Check window convergence.")
    report = dict(
        settings=asdict(settings),
        options=o,
        project_hash=r["simulation_project_sha256"],
        native=met,
        warnings=warnings,
        film_stacks=names,
        fit=fit,
        subpixels_used=sub,
        geometric_specular_fraction=float(ray_power.sum()),
        active_specular_fraction=float(ray_power[cap["active"]].sum()),
        active_fraction_of_roi=float(planes["active_prf"].sum()),
        branches=[],
    )
    rng = np.random.default_rng(o["seed"])
    surfaces = cap["surfaces"]
    mirrors = [i for i, s in enumerate(surfaces) if s.interaction == "reflect"]
    interfaces = [i for i, s in enumerate(surfaces) if s.interaction == "refract"]
    radius = detector.diameter / 2
    planes["detector_edges_mm"] = np.linspace(-radius, radius, 129)

    def branch(key, reps, **kwargs):
        hist = np.zeros((128, 128))
        totals = []
        hits = 0
        for j in range(reps):
            if progress and not progress(j, reps):
                raise InterruptedError("Cancelled")
            points, power = trace(project, cap, settings, o, tables, rng=rng, **kwargs)
            inside = active(points)
            hits += int(inside.sum())
            totals.append(float(power[inside].sum()))
            hist += np.histogram2d(
                *points[inside, ::-1].T,
                bins=planes["detector_edges_mm"],
                weights=power[inside],
            )[0]
        planes[key] = hist / reps
        report["branches"].append(
            dict(
                name=key,
                hits=hits,
                trials=reps,
                incident_fraction=float(np.mean(totals)),
                standard_error=(
                    float(np.std(totals, ddof=1) / np.sqrt(reps)) if reps > 1 else None
                ),
            )
        )

    report["sequence"] = [s.label for s in surfaces]
    if o["ghosts"]:
        for b in interfaces:
            for a in interfaces:
                if a < b:
                    branch(f"ghost_{b}_{a}", 1, pair=(a, b))
        if o["detector_reflection"]:
            for a in sorted(interfaces + mirrors):
                branch(f"return_{a}", 1, pair=(a, len(surfaces) - 1))
    if o["scatter_fraction"]:
        for i in mirrors:
            branch(f"scatter_{i}", o["repeats"], diffuse=i)
    if o["convergence"]:
        fine = 2 * settings.pupil_samples - 1
        if fine > 257:
            raise ValueError("Use at most 129 starting samples for refinement")
        refined = study(
            project,
            replace(settings, pupil_samples=fine),
            folder / "refined",
            progress,
            **{**o, "convergence": False},
        )
        with np.load(folder / "refined" / "physical.npz") as data:
            report["prf_total_variation"] = float(
                np.abs(planes["prf"] - data["prf"]).sum() / 2
            )
        report["active_fraction_change"] = (
            refined["active_specular_fraction"] - report["active_specular_fraction"]
        )
        if report["prf_total_variation"] > 0.01:
            warnings.append(
                "PRF changed by over 1% in total variation under refinement"
            )
    project.save(folder / "source.json")
    np.savez_compressed(folder / "physical.npz", **planes)
    with (folder / "modes.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fit["terms"][0].keys())
        writer.writeheader()
        writer.writerows(fit["terms"])
    (folder / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False))
    return report


def run_lab(window):
    from PySide6.QtWidgets import QMessageBox
    from .background_job import run_job
    from .sweep_inputs import new_output_folder
    from copy import deepcopy

    try:
        project = deepcopy(window.project)
        base = project_imaging_defaults(project)
        from .study_editor import StudyEditor

        editor = StudyEditor(window, project)
        if not editor.exec():
            return
        cfg = editor.config.copy()
        settings = replace(
            base, **{k: cfg.pop(k) for k in list(cfg) if k in asdict(base)}
        )
        folder = new_output_folder(project.name, kind="physical")
        result = run_job(
            window,
            "Direct diffraction and secondary light",
            lambda tick: study(project, settings, folder, tick, **cfg),
        )
        view_study(window, folder)
    except Exception as exc:
        QMessageBox.warning(window, "Physical optics", str(exc))


if __name__ == "__main__":
    import argparse
    from .model import Project

    parser = argparse.ArgumentParser()
    parser.add_argument("project")
    parser.add_argument("output")
    parser.add_argument("--config")
    args = parser.parse_args()
    p = Project.load(args.project)
    cfg = json.loads(Path(args.config).read_text()) if args.config else {}
    base = project_imaging_defaults(p)
    settings = replace(base, **{k: cfg.pop(k) for k in list(cfg) if k in asdict(base)})
    study(p, settings, args.output, **cfg)


def view_study(parent, folder):
    from PySide6.QtWidgets import (
        QDialog,
        QVBoxLayout,
        QTabWidget,
        QPlainTextEdit,
        QComboBox,
        QWidget,
        QLabel,
    )
    from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
    from matplotlib.figure import Figure

    dlg = QDialog(parent)
    dlg.setWindowTitle("Physical optics results")
    dlg.resize(850, 680)
    layout = QVBoxLayout(dlg)
    layout.addWidget(QLabel(str(folder)))
    tabs = QTabWidget()
    layout.addWidget(tabs)
    results = json.loads((folder / "report.json").read_text())
    page = QWidget()
    body = QVBoxLayout(page)
    choice = QComboBox()
    body.addWidget(choice)
    fig = Figure(layout="constrained")
    canvas = FigureCanvasQTAgg(fig)
    body.addWidget(canvas)
    tabs.addTab(page, "Images")
    with np.load(folder / "physical.npz") as file:
        arrays = {k: file[k] for k in file.files if file[k].ndim == 2}
        for label, value in zip("IQUV", file["stokes"]):
            arrays["Stokes " + label] = value
        half = file["detector_edges_mm"][-1]
        axis = file["axis_mm"]
    choice.addItems(
        ["psf", "prf", "active_prf", "residual_waves", "mask", "seed_gram"]
        + [
            k
            for k in arrays
            if k.startswith(("Stokes", "return_", "scatter_", "ghost_"))
        ]
    )

    def plot(name):
        fig.clear()
        ax = fig.subplots()
        kw = {}
        if name.startswith(("return_", "scatter_", "ghost_")):
            kw["extent"] = (-half, half, -half, half)
            ax.set_xlabel("Detector X (mm)")
            ax.set_ylabel("Detector Y (mm)")
        elif name.startswith("Stokes") or name in ("psf", "prf", "active_prf"):
            lim = (axis[-1] + (axis[1] - axis[0]) / 2) * 1000
            kw["extent"] = (-lim, lim, -lim, lim)
            ax.set_xlabel("Local X (µm)")
            ax.set_ylabel("Local Y (µm)")
        image = ax.imshow(arrays[name], origin="lower", interpolation="nearest", **kw)
        fig.colorbar(image, ax=ax)
        ax.set_title(name)
        canvas.draw_idle()

    choice.currentTextChanged.connect(plot)
    plot("psf")
    for title, text in [
        ("Modes", (folder / "modes.csv").read_text()),
        ("Diagnostics", json.dumps(results, indent=2)),
    ]:
        tab = QPlainTextEdit()
        tab.setReadOnly(True)
        tab.setPlainText(text)
        tabs.addTab(tab, title)
    dlg.exec()
