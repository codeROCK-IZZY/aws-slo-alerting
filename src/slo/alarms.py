"""Alerting strategies evaluated minute by minute over a simulated month.

Windows are trailing and evaluated every minute. CloudWatch evaluates an alarm at the end of each period,
so a deployed long-window alarm can lag by up to one period; the evaluation reports the idealised
timing and the docs discuss the difference.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from .policy import BurnAlert


def window_ratio(errors: np.ndarray, requests: np.ndarray, minutes: int) -> np.ndarray:
    """Error ratio over the trailing ``minutes`` at every minute (0 where there was no traffic)."""
    e = np.concatenate([[0], np.cumsum(errors)])
    r = np.concatenate([[0], np.cumsum(requests)])
    idx = np.arange(1, len(errors) + 1)
    lo = np.maximum(idx - minutes, 0)
    num = e[idx] - e[lo]
    den = r[idx] - r[lo]
    return np.divide(num, den, out=np.zeros(len(errors)), where=den > 0)  # type: ignore[no-any-return]


@dataclass(frozen=True)
class Signals:
    page: np.ndarray  # bool per minute
    ticket: np.ndarray


Strategy = Callable[[np.ndarray, np.ndarray], Signals]


def burn_rate(alerts: list[BurnAlert], slo: float) -> Strategy:
    def run(errors: np.ndarray, requests: np.ndarray) -> Signals:
        page = np.zeros(len(errors), dtype=bool)
        ticket = np.zeros(len(errors), dtype=bool)
        for a in alerts:
            thr = a.threshold(slo)
            firing = (window_ratio(errors, requests, a.long_minutes) > thr) & (
                window_ratio(errors, requests, a.short_minutes) > thr
            )
            if a.severity == "page":
                page |= firing
            else:
                ticket |= firing
        return Signals(page, ticket)

    return run


def single_window(alerts: list[BurnAlert], slo: float) -> Strategy:
    """Ablation: the same burn rates on the long window only (no short window to confirm recovery)."""

    def run(errors: np.ndarray, requests: np.ndarray) -> Signals:
        page = np.zeros(len(errors), dtype=bool)
        ticket = np.zeros(len(errors), dtype=bool)
        for a in alerts:
            firing = window_ratio(errors, requests, a.long_minutes) > a.threshold(slo)
            if a.severity == "page":
                page |= firing
            else:
                ticket |= firing
        return Signals(page, ticket)

    return run


def static(threshold: float, minutes: int) -> Strategy:
    """The common alarm: error rate above a fixed value over a short window pages someone."""

    def run(errors: np.ndarray, requests: np.ndarray) -> Signals:
        firing = window_ratio(errors, requests, minutes) > threshold
        return Signals(firing, np.zeros(len(errors), dtype=bool))

    return run


def events(signal: np.ndarray, merge_gap: int = 15) -> list[int]:
    """Minutes at which a notification is sent: rising edges, merging re-fires within ``merge_gap``."""
    edges = np.flatnonzero(signal[1:] & ~signal[:-1]) + 1
    if len(signal) and signal[0]:
        edges = np.concatenate([[0], edges])
    out: list[int] = []
    on = np.flatnonzero(signal)
    for e in edges:
        prev = on[on < e]
        if out and len(prev) and e - prev[-1] <= merge_gap:
            continue
        out.append(int(e))
    return out
