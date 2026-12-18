"""One numeric code path for every regeneration, whatever processor runs it (round 23).

numpy picks SIMD code for the processor it runs on (AVX-512 here, AVX2 on many GitHub runners).
Its last bits differ (sums, sin, exp and the like), so outputs regenerated on another machine
differed from the committed ones in the last digit, in the sign of a zero, or in a rounding that a
last bit tipped over. verify_all.py, the test suite (tests/conftest.py) and the CI workflow
(.github/workflows/ci.yml, checked by a test) set these variables before numpy is imported, so
numpy uses only its x86-64-v2 baseline, on every machine.

BLAS and LAPACK (OpenBLAS) also pick kernels per processor. Forcing one kernel everywhere
(OPENBLAS_CORETYPE) crashed on GitHub's newer AMD runners, so instead the pipeline makes no BLAS or
LAPACK call: its fits are in flightreplay/numeric.py, and a test keeps them out of the code. One
BLAS thread stays pinned for the tests that still use BLAS directly.

This module must not import numpy.
"""
import os

PINNED = {
    # numpy keeps the X86_V2 baseline; names a build does not dispatch are ignored by numpy
    "NPY_DISABLE_CPU_FEATURES": "X86_V3 X86_V4 AVX512_ICL AVX512_SPR",
    "OPENBLAS_NUM_THREADS": "1",
    "OMP_NUM_THREADS": "1",
}


def apply(environ=os.environ):
    """Set the pinned variables (overriding any other value). Call before numpy is imported."""
    environ.update(PINNED)
    return environ


def problems(sys_modules=None):
    """Reasons the pin is not in effect in this process (empty if it is)."""
    import sys
    mods = sys.modules if sys_modules is None else sys_modules
    probs = [f"{k}={os.environ.get(k)!r}, expected {v!r}" for k, v in PINNED.items() if os.environ.get(k) != v]
    np = mods.get("numpy")
    if np is not None:
        try:
            from numpy._core._multiarray_umath import __cpu_dispatch__ as disp, __cpu_features__ as feats
        except ImportError:        # pragma: no cover (older numpy)
            disp, feats = [], {}
        on = [f for f in disp if feats.get(f)]
        if on:
            probs.append(f"numpy dispatches {', '.join(on)} (it was imported before the pin was set)")
    return probs
