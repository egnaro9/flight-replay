"""Curve fits that give the same bits on every machine (round 23).

numpy's polyfit and linalg norm, scipy's Savitzky-Golay filter and matrix products call BLAS/LAPACK, and
OpenBLAS picks different kernels on different processors, so their last bits differed between
this machine and GitHub's runners, enough to tip a rounding in telemetry.csv. Forcing one
OpenBLAS kernel everywhere crashed on newer AMD processors. So the pipeline does its fits here
instead, with no BLAS or LAPACK call:

- savgol_rate: Savitzky-Golay first derivative with scipy's mode="interp" edges. The weights
  are computed exactly in rational arithmetic and applied in a fixed order.
- polyfit: least squares by Householder QR in Python floats, with math.fsum for every sum and
  one step of iterative refinement.
- unit_dot / vec_norm: row dot products and norms as elementwise products and numpy sums.

numpy's own SIMD code is pinned separately (scripts/numeric_env.py).
"""
import math
from fractions import Fraction
from functools import lru_cache

import numpy as np


# ---------------------------------------------------------------- Savitzky-Golay

def _solve_exact(m, b):
    """Solve m u = b exactly (Fractions, Gauss-Jordan; m is symmetric positive definite)."""
    n = len(b)
    a = [list(row) + [b[i]] for i, row in enumerate(m)]
    for k in range(n):
        p = next(i for i in range(k, n) if a[i][k] != 0)
        a[k], a[p] = a[p], a[k]
        piv = a[k][k]
        a[k] = [x / piv for x in a[k]]
        for i in range(n):
            if i != k and a[i][k] != 0:
                f = a[i][k]
                a[i] = [x - f * y for x, y in zip(a[i], a[k])]
    return [a[i][n] for i in range(n)]


@lru_cache(maxsize=None)
def sg_weights(window, polyorder, pos):
    """Weights w (len window) with sum(w[j] * y[j]) = d/dx of the least-squares polynomial
    of order polyorder through (j, y[j]), j = 0 .. window-1, evaluated at x = pos."""
    if not (0 <= pos < window) or polyorder >= window:
        raise ValueError("bad Savitzky-Golay window")
    xs = range(window)
    cols = polyorder + 1
    m = [[sum(Fraction(x) ** (r + c) for x in xs) for c in range(cols)] for r in range(cols)]
    g = [Fraction(0)] + [k * Fraction(pos) ** (k - 1) for k in range(1, cols)]
    u = _solve_exact(m, g)
    return tuple(float(sum(Fraction(x) ** k * u[k] for k in range(cols))) for x in xs)


def _apply(w, y, start, count):
    """sum_j w[j] * y[start + j + i] for i in range(count), summed in a fixed order."""
    acc = np.zeros(count)
    for j, wj in enumerate(w):
        acc = acc + wj * y[start + j:start + j + count]
    return acc


def savgol_rate(y, window, polyorder, delta=1.0):
    """First derivative like scipy.signal.savgol_filter(y, window, polyorder, deriv=1,
    delta=delta) with its default mode="interp": the centred fit inside, and the fit
    through the first and last windows at the edges."""
    y = np.asarray(y, float)
    n = len(y)
    if window % 2 != 1 or window > n:
        raise ValueError("window must be odd and no longer than the data")
    half = window // 2
    out = np.empty(n)
    if n > 2 * half:
        out[half:n - half] = _apply(sg_weights(window, polyorder, half), y, 0, n - 2 * half)
    for p in range(half):
        out[p] = _apply(sg_weights(window, polyorder, p), y, 0, 1)[0]
        q = window - half + p
        out[n - half + p] = _apply(sg_weights(window, polyorder, q), y, n - window, 1)[0]
    return out / delta


# ---------------------------------------------------------------- least squares

def polyfit(x, y, deg):
    """Least-squares polynomial coefficients, highest power first (like np.polyfit),
    by Householder QR on the column-scaled Vandermonde matrix, in Python floats, with one
    step of iterative refinement (residuals summed exactly with math.fsum), so that data on
    an exact polynomial gives its exact coefficients."""
    xs = [float(v) for v in np.asarray(x, float).ravel()]
    ys = [float(v) for v in np.asarray(y, float).ravel()]
    n, m = len(xs), deg + 1
    if n != len(ys) or n < m or deg < 0:
        raise ValueError("polyfit needs at least deg + 1 points")
    raw = [[v ** (deg - c) for v in xs] for c in range(m)]            # highest power first
    scale = []
    for c in raw:
        s = math.sqrt(math.fsum(v * v for v in c))
        scale.append(s if s > 0 else 1.0)
    cols = [[v / s for v in c] for c, s in zip(raw, scale)]
    refl = []                                                          # Householder vectors
    for k in range(m):
        xk = cols[k][k:]
        nrm = math.sqrt(math.fsum(v * v for v in xk))
        v = list(xk)
        v[0] -= -nrm if xk[0] >= 0 else nrm
        vv = math.fsum(t * t for t in v)
        refl.append((v, vv))
        if nrm == 0.0 or vv == 0.0:
            continue
        for c in range(k, m):
            s = 2.0 * math.fsum(v[i] * cols[c][k + i] for i in range(n - k)) / vv
            for i in range(n - k):
                cols[c][k + i] -= s * v[i]
    rmax = max(abs(cols[k][k]) for k in range(m))
    if rmax == 0.0 or min(abs(cols[k][k]) for k in range(m)) <= n * 2.2e-16 * rmax:
        raise np.linalg.LinAlgError("polyfit: the points do not determine a polynomial of this degree")

    def solve(rhs):
        b = list(rhs)
        for k, (v, vv) in enumerate(refl):
            if vv == 0.0:
                continue
            s = 2.0 * math.fsum(v[i] * b[k + i] for i in range(n - k)) / vv
            for i in range(n - k):
                b[k + i] -= s * v[i]
        z = [0.0] * m
        for k in range(m - 1, -1, -1):
            z[k] = (b[k] - math.fsum(cols[c][k] * z[c] for c in range(k + 1, m))) / cols[k][k]
        return z

    coef = [c / s for c, s in zip(solve(ys), scale)]                   # in the raw basis
    resid = [math.fsum([ys[i]] + [-raw[c][i] * coef[c] for c in range(m)]) for i in range(n)]
    corr = [d / s for d, s in zip(solve(resid), scale)]
    return np.array([c + d for c, d in zip(coef, corr)])


# ---------------------------------------------------------------- dot products

def rows_dot(mat, v):
    """mat @ v for a 2-D mat, in float64, as an elementwise product and a numpy sum (no BLAS)."""
    return (np.asarray(mat, float) * np.asarray(v, float)).sum(axis=1)


def vec_norm(v):
    """Euclidean norm without BLAS."""
    v = np.asarray(v, float)
    return float(np.sqrt((v * v).sum()))
