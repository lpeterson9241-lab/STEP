"""Directed specular branches and seeded single-scatter transport."""

import numpy as np
from dataclasses import replace
from .native_imaging import _advance, _unit, intersect
from .obstructions import blocked_segments
from .coating_optics import evaluate_stack


def fresnel(n, m, cosine):
    ct = np.sqrt(1 - (n / m) ** 2 * (1 - cosine**2) + 0j)
    rs = (n * cosine - m * ct) / (n * cosine + m * ct)
    rp = (m * cosine - n * ct) / (m * cosine + n * ct)
    return (
        rs,
        rp,
        np.sqrt(np.maximum(0, 1 - abs(rs) ** 2)),
        np.sqrt(np.maximum(0, 1 - abs(rp) ** 2)),
    )


def frame(d, normal):
    s = np.cross(d, normal)
    near = np.linalg.norm(s, axis=1) < 1e-10
    s[near] = np.cross(d[near], np.eye(3)[np.argmin(abs(d[near]), axis=1)])
    s = _unit(s)
    return s, np.cross(s, d)


def scatter(d, normal, rng, model, sigma):
    normal = normal.copy()
    normal[np.sum(normal * d, axis=1) < 0] *= -1
    axis = normal if model == "lambertian" else d
    s, p = frame(axis, normal)
    if model == "lambertian":
        u = rng.random(len(d))
        phi = rng.uniform(0, 2 * np.pi, len(d))
        return axis * np.sqrt(1 - u[:, None]) + np.sqrt(u[:, None]) * (
            np.cos(phi[:, None]) * s + np.sin(phi[:, None]) * p
        )
    return _unit(
        d
        + sigma * (s * rng.normal(size=(len(d), 1)) + p * rng.normal(size=(len(d), 1)))
    )


def path(surfaces, pair):
    if pair is None:
        return [(i, False, False) for i in range(len(surfaces))]
    a, b = pair
    return (
        [(i, False, False) for i in range(b)]
        + [(b, True, False)]
        + [(i, False, True) for i in range(b - 1, a, -1)]
        + [(a, True, True)]
        + [(i, False, False) for i in range(a + 1, len(surfaces))]
    )


def trace(project, cap, settings, options, stacks, pair=None, diffuse=None, rng=None):
    primary = pair is None and diffuse is None
    p = (cap["origins"] if primary else cap["launch_grid"]).copy()
    d = np.tile(cap["direction"], (len(p), 1))
    ex, ey = cap["axes"]
    pol = options["polarization"]
    sources = {
        "x": [ex],
        "y": [ey],
        "45": [(ex + ey) / np.sqrt(2)],
        "circular": [(ex + 1j * ey) / np.sqrt(2)],
        "unpolarized": [ex / np.sqrt(2), ey / np.sqrt(2)],
    }[pol]
    E = np.tile(np.asarray(sources, complex), (len(p), 1, 1))
    alive = np.ones(len(p), bool)
    op = np.zeros(len(p))
    n = 1.0
    surfaces = cap["surfaces"]
    glass_k = 0.0
    for i, bounce, reverse in path(surfaces, pair):
        f = surfaces[i]
        idx = np.flatnonzero(alive)
        if not len(idx):
            break
        incoming = d.copy()
        t, _, norm, ok = intersect(f, p[idx], d[idx])
        if glass_k:
            E[idx[ok]] *= np.exp(
                -2 * np.pi * glass_k * 1000 * t[ok] / settings.wavelength_um
            )[:, None, None]
        normal = np.zeros_like(d)
        normal[idx] = norm
        if not primary:
            ids = idx[ok]
            objects = cap["mechanics"] + [
                (None, None, a)
                for a in surfaces
                if a.interaction == "reflect" and a.cid != f.cid
            ]
            if len(ids) and objects:
                blocked, _ = blocked_segments(objects, p[ids], d[ids], t[ok])
                alive[ids[blocked]] = False
        m = (
            next(
                (
                    a.n_after
                    for a in reversed(surfaces[:i])
                    if a.interaction == "refract"
                ),
                1.0,
            )
            if reverse
            else f.n_after
        )
        step = replace(f, interaction="reflect") if bounce else replace(f, n_after=m)
        ids, n2, _ = _advance(
            step, p, d, op, n, alive, clip=bounce or f.interaction != "detector"
        )
        if not len(ids):
            break
        if step.interaction not in ("reflect", "refract"):
            continue
        old = incoming[ids]
        new = d[ids]
        N = normal[ids]
        cosine = np.clip(abs(np.sum(old * N, axis=1)), 1e-12, 1)
        if f.interaction == "refract":
            rs, rp, ts, tp = fresnel(n, m, cosine)
            cs, cp = (rs, rp) if bounce else (ts, tp)
            if i in stacks:
                cs, cp = film_pair(
                    n, m, cosine, stacks[i], settings.wavelength_um, bounce
                )
        elif f.interaction == "detector":
            cs = -np.sqrt(options["detector_reflection"])
            cp = -cs
        else:
            cs, cp = -1.0, 1.0
            if i in stacks:
                a, b = stacks[i]
                angle = np.rad2deg(np.arccos(cosine))
                cs = np.interp(angle, a, b[:, 0])
                cp = -np.interp(angle, a, b[:, 1])
            fraction = options["scatter_fraction"]
            scale = np.sqrt(fraction if i == diffuse else 1 - fraction)
            cs = cs * scale
            cp = cp * scale
        s, q = frame(old, N)
        if i == diffuse:
            new = scatter(
                new, N, rng, options["scatter_model"], options["sigma_mrad"] * 0.001
            )
            alive[ids[np.sum(new * N, axis=1) * np.sum(old * N, axis=1) >= 0]] = False
            d[ids] = new
        out_s = _unit(s - new * np.sum(s * new, axis=1)[:, None])
        out_p = np.cross(out_s, new)

        def part(axis, factor, target):
            return (
                np.einsum("ijk,ik->ij", E[ids], axis)[:, :, None]
                * np.broadcast_to(factor, (len(ids),))[:, None, None]
                * target[:, None, :]
            )

        E[ids] = part(s, cs, out_s) + part(q, cp, out_p)
        if step.interaction == "refract":
            from .catalog import interpolate_nk

            lens = next(c for c in project.components if c.id == f.cid)
            glass_k = (
                (
                    interpolate_nk(
                        project.material_library[lens.material], settings.wavelength_um
                    )[1]
                    or 0.0
                )
                if n2 != 1
                else 0.0
            )
        n = n2
    if primary:
        if not alive.all():
            raise ValueError("Jones replay disagrees with primary trace")
        return E
    det = surfaces[-1]
    R = det.transform
    xy = (p[alive] - R[:3, 3]) @ R[:3, :2]
    power = np.sum(abs(E[alive]) ** 2, axis=(1, 2)) / cap["launched"]
    return xy, power


def mirror_tables(project, cap, wavelength):
    tables = {}
    names = {}
    for i, s in enumerate(cap["surfaces"]):
        if s.interaction not in ("reflect", "refract"):
            continue
        c = next(c for c in project.components if c.id == s.cid)
        key = (
            "semantic:optical_back"
            if s.label.endswith(" / back")
            else "semantic:optical_front"
        )
        name = c.surface_properties.get(key, {}).get("coating", c.coating)
        stack = project.coating_library.get(name, {}).get("film_stack")
        if stack is None:
            continue
        if stack.get("incident", "vacuum") != "vacuum":
            raise ValueError("Define stacks from vacuum toward substrate")
        if s.interaction == "refract":
            from .coating_optics import validate_stack, complex_index

            validate_stack(stack, project.material_library)
            if stack["substrate"] != c.material:
                raise ValueError(
                    "Lens stack substrate must match the assigned lens material"
                )
            tables[i] = [
                (
                    complex_index(
                        project.material_library[layer["material"]], wavelength
                    ),
                    layer["thickness_nm"],
                )
                for layer in stack["layers"]
            ]
            names[str(i)] = name
            continue
        angles = np.linspace(0, 89.99999, 901)
        rows = [
            evaluate_stack(stack, project.material_library, wavelength, x)
            for x in angles
        ]
        tables[i] = (angles, np.array([[r[k]["r"] for k in ("s", "p")] for r in rows]))
        names[str(i)] = name
    return tables, names


def film_pair(n, m, cosine, layers, wavelength, bounce):
    from .coating_optics import film_response

    angles, inv = np.unique(
        np.round(np.rad2deg(np.arccos(cosine)), 5), return_inverse=True
    )
    layers = layers if n == 1 else list(reversed(layers))

    def channel(pol):
        rows = [
            film_response(wavelength, min(a, 89.99999), n, m, layers, pol)
            for a in angles
        ]
        if bounce:
            return np.array([v["r"] for v in rows])[inv] * (1 if pol == "s" else -1)
        return np.array(
            [np.sqrt(v["T"]) * np.exp(1j * np.angle(v["t"])) for v in rows]
        )[inv]

    return channel("s"), channel("p")
