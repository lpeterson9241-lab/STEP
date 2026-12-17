"""Discrete pupil bases and direct scalar Green function quadrature. Lengths in mm."""

import numpy as np
from .advanced_analysis import radial_basis


def modes(
    wave, amplitude, order=5, basis="actual", epsilon=0.0, radius=1.0, weighted=True
):
    a = np.asarray(amplitude, float)
    z = np.asarray(wave, float)
    if (
        z.ndim != 2
        or z.shape != a.shape
        or basis not in ("actual", "annular", "disk")
        or not 0 < radius <= 2
        or not 0 <= epsilon < 1
        or not 0 <= order <= 10
        or int(order) != order
    ):
        raise ValueError("Check wavefront grid, mode family, radius and order")
    if basis != "annular" and epsilon:
        raise ValueError("Inner radius applies only to annular mode")
    y, x = np.indices(z.shape, dtype=float)
    r0 = (max(z.shape) - 1) * radius / 2
    if r0 <= 0:
        raise ValueError("Empty pupil")
    x = (x - (z.shape[1] - 1) / 2) / r0
    y = (y - (z.shape[0] - 1) / 2) / r0
    r = np.hypot(x, y)
    mask = np.isfinite(z) & np.isfinite(a) & (a > 0)
    if basis == "actual":
        if not mask.any():
            raise ValueError("No illuminated samples")
        r0 *= r[mask].max()
        r = r / r[mask].max()
    else:
        mask &= (r >= epsilon) & (r <= 1)
    w = a[mask] ** 2 if weighted else np.ones(mask.sum())
    if len(w) < (order + 1) * (order + 2) // 2 or r0 <= 0:
        raise ValueError("Too few pupil samples")
    w /= w.sum()
    sw = np.sqrt(w)
    theta = np.arctan2(y[mask], x[mask])
    labels = []
    cols = []
    for n in range(int(order) + 1):
        for m in range(n % 2, n + 1, 2):
            powers, co = radial_basis(n, m, epsilon)
            radial = r[mask][:, None] ** powers @ co
            for sign in ([1, -1] if m else [1]):
                cols.append(
                    radial
                    if not m
                    else radial
                    * np.sqrt(2)
                    * (np.cos if sign == 1 else np.sin)(m * theta)
                )
                labels.append((n, m * sign))
    A = np.column_stack(cols)
    Q, R = np.linalg.qr(A * sw[:, None], mode="reduced")
    condition = np.linalg.cond(R)
    if not np.isfinite(condition) or condition > 1e7:
        raise ValueError("Rank deficient pupil. Reduce order")
    signs = np.sign(np.diag(R))
    Q *= signs
    R *= signs[:, None]
    b = Q.T @ (sw * z[mask])
    c = np.linalg.solve(R, b)
    residual = np.full_like(z, np.nan)
    residual[mask] = z[mask] - A @ c
    coeff = b if basis == "actual" else c
    summary = dict(
        basis=basis,
        weight="intensity" if weighted else "uniform",
        samples=int(mask.sum()),
        radius_samples=float(r0),
        condition=float(condition),
        residual_rms=float(np.linalg.norm(sw * residual[mask])),
        terms=[
            dict(n=n, m=m, waves=float(v), seed_fit_waves=float(t))
            for (n, m), v, t in zip(labels, coeff, c)
        ],
    )
    return summary, dict(
        residual_waves=residual,
        mask=mask,
        weights=w,
        seed_to_orthogonal=np.linalg.inv(R),
        seed_gram=R.T @ R,
    )


def huygens(xy, L, opd, area, fields, wavelength, axis, progress=None):
    """Direct Rayleigh-Sommerfeld I using residual OPD relative to the chief focus."""
    if L <= 0 or wavelength <= 0 or len(axis) < 2:
        raise ValueError("Invalid propagation geometry")
    k = 2 * np.pi / wavelength
    x, y = xy.T
    r0 = np.sqrt(L * L + x * x + y * y)
    u, v = np.meshgrid(axis, axis)
    out = np.zeros((u.size, fields.shape[1]), complex)
    source = fields * (area * np.exp(1j * k * opd))[:, None]
    batch = max(1, min(256, 250000 // len(x)))
    for start in range(0, u.size, batch):
        if progress and not progress(start, u.size):
            raise InterruptedError("Cancelled")
        sl = slice(start, start + batch)
        delta = u.ravel()[sl, None] * (u.ravel()[sl, None] - 2 * x) + v.ravel()[
            sl, None
        ] * (v.ravel()[sl, None] - 2 * y)
        r = np.sqrt(r0 * r0 + delta)
        kernel = (
            np.exp(1j * k * delta / (r + r0))
            * L
            * (1 / r - 1j * k)
            / (2 * np.pi * r * r)
        )
        out[sl] = np.einsum("ij,jk->ik", kernel, source, optimize=False)
    return out.reshape((*u.shape, -1))
