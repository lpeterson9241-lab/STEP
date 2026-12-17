"""Bounded multi-field geometric merit and Gaussian manufacturing trials."""

from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import json
import numpy as np
from scipy.optimize import least_squares
from .native_imaging import project_imaging_defaults, simulate


def design(
    project,
    folder,
    variables,
    fields=((0.0, 0.0),),
    wavelengths=None,
    iterations=10,
    trials=0,
    seed=7,
    minimum_pupil=0.5,
):
    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise ValueError("Choose an empty directory")
    base = replace(
        project_imaging_defaults(project),
        pupil_samples=33,
        fft_padding=2,
        max_ray_overlays=0,
    )
    cases = [
        replace(base, field_xy_deg=tuple(f), wavelength_um=w)
        for f in fields
        for w in (wavelengths or [base.wavelength_um])
    ]
    if not variables or not cases or not 0 < minimum_pupil <= 1 or trials < 0:
        raise ValueError("Check design inputs")

    def slot(p, v):
        c = p.components[v["index"]]
        key = v["key"]
        if key in ("position", "rotation"):
            return getattr(c, key), v["axis"]
        if key not in (
            "radius",
            "conic",
            "front_radius",
            "back_radius",
            "a4",
            "a6",
            "a8",
        ):
            raise ValueError("Unsupported variable")
        return c.params, key

    x0 = []
    lo = []
    hi = []
    sigma = []
    for v in variables:
        data, key = slot(project, v)
        x0.append(data[key])
        lo.append(v["min"])
        hi.append(v["max"])
        sigma.append(v.get("sigma", 0.0))

    def build(x):
        p = deepcopy(project)
        for v, t in zip(variables, x):
            data, key = slot(p, v)
            data[key] = float(t)
        return p

    def measure(x):
        values = []
        for case in cases:
            m = simulate(build(x), case)["metrics"]
            if (
                m["geometric_pupil_fraction"] < minimum_pupil
                or m["active_hits"] != m["plane_hits"]
            ):
                raise ValueError("Insufficient pupil or active sensor coverage")
            values.append(m["geometric_rms_spot_um"])
        return values

    initial = measure(x0)

    def merit(x):
        try:
            return measure(x)
        except ValueError:
            return [1e6] * len(cases)

    fit = least_squares(
        merit, x0, bounds=(lo, hi), max_nfev=iterations, x_scale="jac", diff_step=1e-5
    )
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(trials):
        x = rng.normal(fit.x, sigma)
        row = {"trial": i, "values": x.tolist()}
        try:
            row["spot_um"] = measure(x)
        except ValueError as exc:
            row["failure"] = str(exc)
        rows.append(row)
    report = dict(
        variables=variables,
        fields=fields,
        wavelengths=wavelengths or [base.wavelength_um],
        minimum_pupil=minimum_pupil,
        initial_um=initial,
        final_um=measure(fit.x),
        solution=fit.x.tolist(),
        message=fit.message,
        seed=seed,
        trials=rows,
    )
    build(fit.x).save(out / "candidate.json")
    (out / "design.json").write_text(json.dumps(report, indent=2, allow_nan=False))
    return report


if __name__ == "__main__":
    import sys
    from .model import Project

    source, config, dest = sys.argv[1:]
    design(Project.load(source), dest, **json.loads(Path(config).read_text()))
