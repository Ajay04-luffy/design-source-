"""Measurements on simulated waveforms, in Python, so every analysis is measured the same way.
x is time (s) or frequency (Hz); y the vector (for AC: magnitude in dB or phase in degrees)."""
import math


def window(x, y, t0=None, t1=None):
    pts = [(a, b) for a, b in zip(x, y) if (t0 is None or a >= t0) and (t1 is None or a <= t1)]
    if not pts:
        raise ValueError("no points in the measurement window")
    return [a for a, _ in pts], [b for _, b in pts]


def final(x, y):
    return y[-1]


def average(x, y, t0=None, t1=None):
    """Time-weighted average (trapezoid), not a plain mean: ngspice steps are uneven."""
    x, y = window(x, y, t0, t1)
    if len(x) < 2:
        return y[0]
    area = sum((x[i + 1] - x[i]) * (y[i] + y[i + 1]) / 2 for i in range(len(x) - 1))
    return area / (x[-1] - x[0])


def maximum(x, y, t0=None, t1=None):
    return max(window(x, y, t0, t1)[1])


def minimum(x, y, t0=None, t1=None):
    return min(window(x, y, t0, t1)[1])


def integral(x, y, t0=None, t1=None):
    """Trapezoid integral, e.g. energy from power."""
    x, y = window(x, y, t0, t1)
    return sum((x[i + 1] - x[i]) * (y[i] + y[i + 1]) / 2 for i in range(len(x) - 1))


def duration_above(x, y, level, t0=None, t1=None):
    """Total time y spends above `level`."""
    x, y = window(x, y, t0, t1)
    return sum(x[i + 1] - x[i] for i in range(len(x) - 1) if (y[i] + y[i + 1]) / 2 > level)


def crossing(x, y, level, rising=True, start=None):
    """First x where y crosses `level` (linear interpolation), or None."""
    for i in range(len(x) - 1):
        if start is not None and x[i] < start:
            continue
        a, b = y[i], y[i + 1]
        if (rising and a < level <= b) or (not rising and a > level >= b):
            return x[i] + (level - a) * (x[i + 1] - x[i]) / (b - a)
    return None


def rise_time(x, y, low, high, lo_frac=0.1, hi_frac=0.9):
    t1 = crossing(x, y, low + lo_frac * (high - low))
    t2 = crossing(x, y, low + hi_frac * (high - low), start=t1)
    return None if t1 is None or t2 is None else t2 - t1


def settling(x, y, target, band, t0=0.0):
    """Last time y is outside target ± band after t0 (None if it never settles inside the band by the end)."""
    last = None
    for a, b in zip(x, y):
        if a >= t0 and abs(b - target) > band:
            last = a
    return t0 if last is None else (None if last == x[-1] else last)


def corner(f, mag_db, drop=3.0):
    """-3 dB frequency (falling), relative to the first point."""
    return crossing(f, mag_db, mag_db[0] - drop, rising=False)


def phase_margin(f, mag_db, phase_deg):
    """(crossover frequency, phase margin in degrees) of a loop gain: 180 + phase at |T| = 0 dB."""
    fc = crossing(f, mag_db, 0.0, rising=False)
    if fc is None:
        return None, None
    i = next(k for k in range(len(f) - 1) if f[k] <= fc <= f[k + 1])
    t = (math.log(fc) - math.log(f[i])) / (math.log(f[i + 1]) - math.log(f[i]))
    ph = phase_deg[i] + t * (phase_deg[i + 1] - phase_deg[i])
    return fc, 180.0 + ph
