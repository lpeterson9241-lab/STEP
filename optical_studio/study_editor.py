"""Guided physical study settings. Source of truth for the form and JSON reference."""

from dataclasses import asdict, replace
from pathlib import Path
import json, math
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QTabWidget,
    QScrollArea,
    QWidget,
    QLineEdit,
    QComboBox,
    QPushButton,
    QPlainTextEdit,
    QFileDialog,
    QMessageBox,
)
from .theme import DIALOG_STYLE
from .physical_lab import DEFAULTS
from .native_imaging import project_imaging_defaults

GROUPS = {
    "Illumination": [
        (
            "wavelength_um",
            "Wavelength · µm",
            "One positive value. 0.55 = 550 nm. Drives dispersion, assigned films, diffraction and OPD in waves. Check material spectral ranges.",
        ),
        (
            "field_xy_deg",
            "Field X and Y · degrees",
            "One pair, X then Y, each strictly between −30 and 30. Tilts the incident beam in the entrance frame. Use 0, 0 for on-axis. This runs a single field.",
        ),
        (
            "focus_offset_mm",
            "Focus offset · mm",
            "Signed displacement along detector local Z for this run. 0 keeps its position. Positive Z may point toward or away from the beam. No autofocus.",
        ),
        (
            "polarization",
            "Incident polarization",
            "Launch X or Y selects a linear state. 45° mixes equal in-phase amplitudes. Circular uses (X + iY)/√2. Unpolarized averages independent X and Y intensities. Affects direct fields and secondary power.",
        ),
        (
            "pupil_samples",
            "Entrance samples per side",
            "Odd 17–257. Sets the square ray grid before clipping. More samples resolve narrow supports and improve the exit wavefront, with higher cost.",
        ),
        (
            "convergence",
            "Repeat at finer pupil sampling",
            "On runs a second study with 2N−1 samples per side. Start at 129 or less. Compares normalized PRFs and active specular fractions. Does not refine the image window.",
        ),
    ],
    "Detector & diffraction": [
        (
            "pixel_pitch_um",
            "Square pixel pitch · µm",
            "Positive. Physical width of each local response pixel, shared with the FFT baseline. Changing this does not resize the project’s active sensor.",
        ),
        (
            "pixels",
            "Direct PRF width · pixels",
            "Odd 3–257. Square window centered on the chief hit. A larger window collects more PSF wings. Direct responses are normalized inside this window.",
        ),
        (
            "subpixels",
            "Direct samples per pixel axis",
            "Odd 1–31. A value of 3 integrates 3 × 3 diffraction samples per pixel. Higher values refine the PSF without increasing the pixel count.",
        ),
        (
            "auto_sampling",
            "Automatic diffraction sampling",
            "On raises the subpixel count when required by estimated pupil bandwidth. Off uses the entered count exactly. Neither changes pupil sampling. See subpixels_used in report.json.",
        ),
        (
            "prf_pixels",
            "FFT baseline PRF width",
            "Odd 3–257. Controls the comparison FFT crop and its energy diagnostic only. Use pixels for the direct image.",
        ),
        (
            "fft_padding",
            "FFT padding factor",
            "Integer 2–8. Refines FFT sample spacing without adding rays. The FFT baseline must fit within 2048 × 2048 even in a direct study.",
        ),
    ],
    "Wavefront": [
        (
            "basis",
            "Zernike basis",
            "Actual uses weighted QR on all illuminated samples, including corners and spider gaps. Disk uses circular polynomials. Annular uses a concentric hole. This fit describes geometric OPD before film phase.",
        ),
        (
            "order",
            "Maximum radial order",
            "Integer 0–10. Includes all lower orders. Order 0 fits piston alone. Order 2 adds tilt, defocus and astigmatism. High orders need enough independent pupil samples.",
        ),
        (
            "epsilon",
            "Inner / outer radius",
            "0 ≤ ratio < 1. For annular fitting only. A 30 mm hole in a 100 mm exit pupil gives 0.3. Excludes fit samples without physically blocking rays.",
        ),
        (
            "radius",
            "Reference radius · grid half-spans",
            "Above 0 through 2. A value of 1 reaches the grid edge from the center. Sets the disk or annular fitting region. Actual uses the farthest illuminated sample.",
        ),
        (
            "weighted",
            "Intensity weighting",
            "On weights the fit by squared native pupil amplitude. Off gives equal weight to each valid sample. Changes coefficients and residuals only. Actual modes depend on the mask and weights.",
        ),
    ],
    "Secondary light": [
        (
            "ghosts",
            "Trace ghost reflections",
            "On tests pairs of lens interfaces and enables optional detector returns. A mirror-only system with zero detector reflection has no ghost branches. Results are separate maps.",
        ),
        (
            "detector_reflection",
            "Detector power reflectivity",
            "0 ≤ fraction < 1. 0.04 launches 4% of incident power back toward the optics. Zero disables returns. Does not scale the primary PRF or set sensor efficiency.",
        ),
        (
            "scatter_fraction",
            "Scatter per mirror",
            "0–1 of reflected power at every mirror. 0 disables scatter. 0.01 removes 1% per reflection from the specular beam. Single-scatter maps exclude wall and baffle reflections.",
        ),
        (
            "scatter_model",
            "Scattering direction",
            "Gaussian spreads rays around specular reflection. Lambertian samples the hemisphere about the surface normal with cosine weighting. Both follow the remaining optical sequence.",
        ),
        (
            "sigma_mrad",
            "Gaussian slope width · mrad",
            "Above 0 through 500. Standard deviation of each tangent slope, in milliradians. Larger values broaden the lobe. Independent of the scattered power fraction.",
        ),
        (
            "repeats",
            "Trials per mirror",
            "Integer 1–256. More realizations reduce Monte Carlo noise in scatter maps and take longer. No effect on deterministic ghosts.",
        ),
        (
            "seed",
            "Random seed",
            "Nonnegative integer. Reuse for repeatable scattering trials with identical settings. Change it to test statistical variation.",
        ),
    ],
    "Entrance & tracing": [
        (
            "launch_sign",
            "Launch direction",
            "Select the initial direction along the first component’s local Z axis. Keep the project direction unless testing a different traversal. Does not reverse the saved surface order.",
        ),
        (
            "entrance_diameter_mm",
            "Launch diameter · mm",
            "Blank or null uses the first element’s diameter. A positive override changes the sampled beam size. Physical apertures can still clip the beam.",
        ),
        (
            "entrance_obscuration_mm",
            "Blocked center diameter · mm",
            "Zero or positive, smaller than the launch diameter. Removes central launch rays before tracing. Independent of the Zernike fitting ratio.",
        ),
        (
            "allow_ideal_filter",
            "Permit ideal filter",
            "On allows a filter in the path as a phase-neutral aperture with no spectral attenuation. Off rejects such a path. Has no effect without a filter.",
        ),
        (
            "max_ray_overlays",
            "Native ray preview limit",
            "Integer 0–200. Caps native preview paths only. The physical results viewer does not display those paths. Does not change the number of rays traced.",
        ),
    ],
}
CHOICES = {
    "basis": {
        "actual": "Actual illuminated pupil",
        "disk": "Circular disk",
        "annular": "Annular pupil",
    },
    "polarization": {
        "unpolarized": "Unpolarized",
        "x": "Linear X",
        "y": "Linear Y",
        "45": "Linear 45°",
        "circular": "Circular (+iY)",
    },
    "scatter_model": {"gaussian": "Gaussian", "lambertian": "Lambertian"},
    "launch_sign": {-1: "−Z (−1)", 1: "+Z (+1)"},
}
INTS = "order seed repeats subpixels pixels pupil_samples fft_padding max_ray_overlays prf_pixels".split()
BOOLS = "weighted ghosts auto_sampling convergence allow_ideal_filter".split()
for k in BOOLS:
    CHOICES[k] = {True: "On", False: "Off"}
FIELDS = {k: (t, h) for rows in GROUPS.values() for k, t, h in rows}


def validate(cfg, base, diameter):
    for k, v in cfg.items():
        if k not in FIELDS:
            raise ValueError("Unknown setting " + k)
        if k == "entrance_diameter_mm" and v is None:
            continue
        if k in CHOICES:
            ok = any(type(v) == type(a) and a == v for a in CHOICES[k])
        elif k in INTS:
            ok = type(v) is int
        else:
            vals = v if k == "field_xy_deg" else [v]
            ok = (
                isinstance(vals, (list, tuple))
                and len(vals) == (2 if k == "field_xy_deg" else 1)
                and all(type(x) in (int, float) and math.isfinite(x) for x in vals)
            )
        if not ok:
            raise ValueError(k + " — " + FIELDS[k][1])
    settings = replace(base, **{k: cfg[k] for k in asdict(base)})
    settings.validate()
    for k, ok in [
        ("order", 0 <= cfg["order"] <= 10),
        ("radius", 0 < cfg["radius"] <= 2),
        ("epsilon", 0 <= cfg["epsilon"] < 1),
        ("scatter_fraction", 0 <= cfg["scatter_fraction"] <= 1),
        ("sigma_mrad", 0 < cfg["sigma_mrad"] <= 500),
        ("detector_reflection", 0 <= cfg["detector_reflection"] < 1),
        ("repeats", 1 <= cfg["repeats"] <= 256),
        ("seed", cfg["seed"] >= 0),
        ("convergence", not cfg["convergence"] or cfg["pupil_samples"] <= 129),
        ("pixels", 3 <= cfg["pixels"] <= 257 and cfg["pixels"] % 2),
        ("subpixels", 1 <= cfg["subpixels"] <= 31 and cfg["subpixels"] % 2),
    ]:
        if not ok:
            raise ValueError(k + " — " + FIELDS[k][1])
    if cfg["basis"] != "annular" and cfg["epsilon"]:
        raise ValueError("Set epsilon to 0 or choose annular.")
    d = cfg["entrance_diameter_mm"] or diameter
    if d and cfg["entrance_obscuration_mm"] >= d:
        raise ValueError("Central obscuration must be smaller than launch diameter.")
    return cfg


def button(title, fn):
    b = QPushButton(title)
    b.setAutoDefault(False)
    b.clicked.connect(fn)
    return b


def label(text):
    w = QLabel(text)
    w.setWordWrap(True)
    w.setTextFormat(Qt.PlainText)
    return w


class StudyEditor(QDialog):
    def __init__(self, parent, project):
        super().__init__(parent)
        self.setWindowTitle("Physical optics study")
        self.setStyleSheet(DIALOG_STYLE + """
        QScrollArea, QWidget#page {background:#1c2b38;border:none;}
        QLabel#help {color:#bdd1de;}
        QLabel#key {color:#88cce8;font-size:12px;}
        QLineEdit:disabled,QComboBox:disabled {color:#8ba0ad;background:#253743;}
        QPushButton#run {background:#126a92;font-weight:bold;}
        QPushButton#run:disabled {background:#294254;}
        """)
        screen = self.screen().availableGeometry()
        self.resize(
            min(960, int(screen.width() * 0.92)), min(825, int(screen.height() * 0.88))
        )
        self.base = project_imaging_defaults(project)
        self.defaults = {**asdict(self.base), **DEFAULTS}
        lookup = {c.id: c for c in project.components}
        seq = [
            lookup[i]
            for i in project.metadata.get("optical_sequence", {}).get(
                "component_ids", []
            )
            if i in lookup
        ]
        self.diameter = seq[0].params.get("diameter") if seq else None
        self.mirrors = sum(c.kind == "mirror" for c in seq)
        self.lenses = sum(c.kind == "lens" for c in seq)
        self.filter = any(c.kind == "filter" for c in seq)
        self.controls = {}
        self.notes = {}
        self.busy = True
        main = QVBoxLayout(self)
        main.addWidget(
            label(
                f"{project.name}   •   {self.mirrors} mirrors   •   {self.lenses} lenses   •   "
                + (
                    f"{seq[0].name} → {seq[-1].name}"
                    if seq
                    else "No saved optical path"
                )
            )
        )
        main.addWidget(
            label(
                "One field and wavelength from project defaults. Uses the saved optical sequence and current geometry. Changes apply to this run only."
            )
        )
        self.tabs = QTabWidget()
        main.addWidget(self.tabs, 1)
        for group, rows in GROUPS.items():
            area = QScrollArea()
            area.setWidgetResizable(True)
            page = QWidget()
            page.setObjectName("page")
            area.setWidget(page)
            self.tabs.addTab(area, group.replace("&", "&&"))
            box = QVBoxLayout(page)
            box.setContentsMargins(18, 14, 18, 14)
            box.setSpacing(5)
            for k, title, helptext in rows:
                row = QHBoxLayout()
                box.addLayout(row)
                t = label(title)
                t.setStyleSheet("font-weight:600")
                row.addWidget(t, 1)
                code = label(k)
                code.setObjectName("key")
                row.addWidget(code)
                if k in CHOICES:
                    control = QComboBox()
                    for value, desc in CHOICES[k].items():
                        control.addItem(desc, value)
                    control.currentIndexChanged.connect(self.refresh)
                else:
                    control = QLineEdit()
                    if k == "entrance_diameter_mm":
                        control.setPlaceholderText("From first surface")
                    control.textChanged.connect(self.refresh)
                control.setFixedWidth(208)
                control.setAccessibleName(title)
                self.controls[k] = control
                row.addWidget(control)
                note = label(helptext)
                note.setObjectName("help")
                box.addWidget(note)
                self.notes[k] = note
                box.addSpacing(10)
            box.addStretch()
        self.summary = label("")
        main.addWidget(self.summary)
        row = QHBoxLayout()
        main.addLayout(row)
        row.addWidget(button("Project defaults", lambda: self.load(self.defaults)))
        row.addWidget(button("Edit JSON…", self.json_editor))
        row.addWidget(button("Load…", self.read_file))
        row.addWidget(button("Save…", self.save_file))
        row.addStretch()
        row.addWidget(button("Cancel", self.reject))
        self.run = button("Run study", self.accept)
        self.run.setObjectName("run")
        row.addWidget(self.run)
        self.load(self.defaults)

    def load(self, data):
        if not isinstance(data, dict):
            raise ValueError("Expected a JSON object of settings.")
        cfg = validate({**self.defaults, **data}, self.base, self.diameter)
        self.busy = True
        for k, v in cfg.items():
            w = self.controls[k]
            if k in CHOICES:
                w.setCurrentIndex(list(CHOICES[k]).index(v))
            else:
                w.setText(
                    ""
                    if v is None
                    else ", ".join(map(str, v)) if k == "field_xy_deg" else str(v)
                )
        self.busy = False
        self.refresh()

    def read(self, k):
        w = self.controls[k]
        if k in CHOICES:
            return list(CHOICES[k])[w.currentIndex()]
        s = w.text().strip()
        if k == "entrance_diameter_mm" and s in ("", "null"):
            return None
        try:
            if k == "field_xy_deg":
                return [float(x) for x in s.split(",")]
            return int(s) if k in INTS else float(s)
        except ValueError:
            raise ValueError(k + " — " + FIELDS[k][1]) from None

    def refresh(self, *args):
        if self.busy:
            return
        off = {}
        basis = self.read("basis")
        if basis != "annular":
            off["epsilon"] = (
                "Used only with the annular basis. Effective value is zero."
            )
        if basis == "actual":
            off["radius"] = "Actual mode finds the radius from the illuminated samples."
        if not self.read("ghosts"):
            off["detector_reflection"] = (
                "Enable ghost reflections to trace detector returns."
            )
        if not self.filter:
            off["allow_ideal_filter"] = "No filter in this path."
        if not self.mirrors:
            off["scatter_fraction"] = "No mirrors in this path."
        try:
            scatter = self.read("scatter_fraction")
        except ValueError:
            scatter = 0
        if not self.mirrors or not scatter:
            for k in ["scatter_model", "sigma_mrad", "seed", "repeats"]:
                off[k] = (
                    "No mirror scatter. Requires a mirror and a positive scatter fraction."
                )
        elif self.read("scatter_model") != "gaussian":
            off["sigma_mrad"] = "Lambertian scattering has no Gaussian width."
        for k, w in self.controls.items():
            w.setEnabled(k not in off)
            self.notes[k].setText(
                ("Inactive • " + off[k] + "  " if k in off else "") + FIELDS[k][1]
            )
        try:
            cfg = {}
            for k in self.controls:
                if k == "epsilon" and k in off:
                    cfg[k] = 0.0
                    continue
                try:
                    cfg[k] = self.read(k)
                    if k in off:
                        validate({**self.defaults, k: cfg[k]}, self.base, self.diameter)
                except ValueError:
                    if k not in off:
                        raise
                    cfg[k] = self.defaults[k]
            self.config = validate(cfg, self.base, self.diameter)
            n = cfg["pixels"]
            sub = cfg["subpixels"]
            o = cfg["order"]
            p = cfg["pupil_samples"]
            text = (
                f"Direct PRF {n} × {n}   •   {n*cfg['pixel_pitch_um']:g} µm per side   •   PSF "
                + ("at least " if cfg["auto_sampling"] else "")
                + f"{n*sub} × {n*sub}   •   {(o+1)*(o+2)//2} modes"
            )
            if cfg["convergence"]:
                text += f"   •   Pupil {p} → {2*p-1}"
            if cfg["ghosts"] and not self.lenses and not cfg["detector_reflection"]:
                text += "\nNo ghost paths requested for this mirror-only system. Set detector reflectivity above zero to test returns."
            self.summary.setStyleSheet("color:#97dfcb")
            self.summary.setText(text)
            self.run.setEnabled(True)
        except (ValueError, OverflowError) as exc:
            self.summary.setStyleSheet("color:#ffbc91")
            self.summary.setText(str(exc))
            self.run.setEnabled(False)

    def json_editor(self):
        if not self.run.isEnabled():
            return QMessageBox.warning(self, "Check settings", self.summary.text())
        dlg = QDialog(self)
        dlg.resize(640, 590)
        dlg.setWindowTitle("Study settings · JSON")
        v = QVBoxLayout(dlg)
        v.addWidget(
            label(
                "Paste a configuration object. Missing fields use project defaults. Apply returns to the guided settings."
            )
        )
        edit = QPlainTextEdit(json.dumps(self.config, indent=2))
        v.addWidget(edit)

        def apply():
            try:
                self.load(json.loads(edit.toPlainText()))
                dlg.accept()
            except Exception as exc:
                QMessageBox.warning(dlg, "Check configuration", str(exc))

        v.addWidget(button("Apply JSON", apply))
        dlg.exec()

    def read_file(self):
        name, _ = QFileDialog.getOpenFileName(
            self, "Load study settings", "", "JSON (*.json)"
        )
        if name:
            try:
                self.load(json.loads(Path(name).read_text(encoding="utf-8")))
            except Exception as exc:
                QMessageBox.warning(self, "Cannot load settings", str(exc))

    def save_file(self):
        if not self.run.isEnabled():
            return QMessageBox.warning(self, "Check settings", self.summary.text())
        name, _ = QFileDialog.getSaveFileName(
            self, "Save study settings", "study.json", "JSON (*.json)"
        )
        if name:
            try:
                Path(name).write_text(
                    json.dumps(self.config, indent=2), encoding="utf-8"
                )
            except OSError as exc:
                QMessageBox.warning(self, "Cannot save settings", str(exc))
