"""Synthetic month of per-minute traffic with labelled incidents.

Traffic follows a daily cycle with Poisson noise; errors are binomial at a background rate plus whatever
incident is active. Every incident carries a label decided by its impact on a 99.9% monthly SLO:
"page" (someone should be woken), "ticket" (fix during working hours) or "none" (noise).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

MINUTES_PER_DAY = 1440


@dataclass(frozen=True)
class Incident:
    kind: str
    start: int  # minute index
    minutes: int
    error_rate: float
    label: str  # "page" | "ticket" | "none"

    @property
    def end(self) -> int:
        return self.start + self.minutes


# kind: (label, error-rate range, duration range in minutes, how many per month)
KINDS: dict[str, tuple[str, tuple[float, float], tuple[int, int], int]] = {
    "full outage": ("page", (1.0, 1.0), (10, 25), 1),
    "major failure": ("page", (0.15, 0.30), (20, 60), 1),
    "partial failure": ("page", (0.04, 0.07), (120, 300), 1),
    "slow burn": ("ticket", (0.0035, 0.005), (2 * MINUTES_PER_DAY, 3 * MINUTES_PER_DAY), 1),
    "blip": ("none", (0.2, 0.35), (1, 2), 3),
    "small spike": ("none", (0.015, 0.025), (5, 12), 2),
}


@dataclass
class Month:
    requests: np.ndarray
    errors: np.ndarray
    incidents: list[Incident]


def traffic(days: int, rng: np.random.Generator, base: float = 600.0) -> np.ndarray:
    t = np.arange(days * MINUTES_PER_DAY)
    daily = 0.55 + 0.45 * np.sin(2 * np.pi * (t % MINUTES_PER_DAY) / MINUTES_PER_DAY - np.pi / 2) ** 2
    weekly = np.where((t // MINUTES_PER_DAY) % 7 >= 5, 0.7, 1.0)
    return rng.poisson(base * daily * weekly).astype(np.int64)


def month(seed: int, days: int = 30, background: float = 0.0003) -> Month:
    rng = np.random.default_rng(seed)
    req = traffic(days, rng)
    rate = np.full(req.shape, background)
    total = days * MINUTES_PER_DAY
    taken = np.zeros(total, dtype=bool)
    incidents: list[Incident] = []
    for kind, (label, (lo, hi), (dmin, dmax), count) in KINDS.items():
        for _ in range(count):
            for _attempt in range(200):
                minutes = int(rng.integers(dmin, dmax + 1))
                start = int(rng.integers(MINUTES_PER_DAY, total - minutes - 120))  # not in the first day
                window = slice(max(0, start - 240), min(total, start + minutes + 240))
                if not taken[window].any():  # keep incidents apart so detections can be attributed
                    taken[window] = True
                    er = float(rng.uniform(lo, hi))
                    rate[start : start + minutes] = np.maximum(rate[start : start + minutes], er)
                    incidents.append(Incident(kind, start, minutes, er, label))
                    break
    errors = rng.binomial(req, np.clip(rate, 0, 1)).astype(np.int64)
    return Month(req, errors, sorted(incidents, key=lambda i: i.start))


def budget_share(m: Month, inc: Incident, slo: float = 0.999) -> float:
    """Share of the month's error budget this incident consumed (above background)."""
    budget = (1 - slo) * m.requests.sum()
    return float(m.errors[inc.start : inc.end].sum() / budget)
