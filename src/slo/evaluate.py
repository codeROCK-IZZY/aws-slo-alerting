"""Score alerting strategies over many simulated months.

For each page-worthy incident: was anyone paged within the incident or the hour after it, how long did it
take, and how much of the month's error budget was gone by then. Every page that cannot be attributed to
a page-worthy incident is a false page. Slow burns should raise a ticket (or a page), not go unnoticed.
"""

from __future__ import annotations

import statistics
from typing import Any

import numpy as np

from .alarms import Strategy, burn_rate, events, single_window, static
from .policy import load
from .simulate import Month, month

SLO = 0.999
GRACE = 60  # minutes after an incident ends during which a page still counts as detecting it


def strategies() -> dict[str, Strategy]:
    alerts = load()
    return {
        "multi-window burn rate (this project)": burn_rate(alerts, SLO),
        "burn rate, long window only": single_window(alerts, SLO),
        "static: error rate > 5% for 1 min": static(0.05, 1),
        "static: error rate > 1% for 5 min": static(0.01, 5),
        "static: error rate > SLO (0.1%) for 10 min": static(0.001, 10),
    }


def score(m: Month, strat: Strategy) -> dict[str, Any]:
    sig = strat(m.errors, m.requests)
    pages = events(sig.page)
    tickets = events(sig.ticket)
    budget = (1 - SLO) * m.requests.sum()
    detections: dict[str, list[float]] = {}
    burned: list[float] = []
    missed: list[str] = []
    used = set()
    for inc in m.incidents:
        window = [p for p in pages if inc.start <= p <= inc.end + GRACE]
        if inc.label == "page":
            if window:
                first = window[0]
                detections.setdefault(inc.kind, []).append(first - inc.start)
                burned.append(float(m.errors[inc.start : first].sum() / budget))
            else:
                missed.append(inc.kind)
        if inc.label in ("page", "ticket"):
            used.update(window)
    false_pages = [p for p in pages if p not in used]
    # How long the page signal keeps firing after a page-worthy incident has ended.
    linger = []
    for inc in m.incidents:
        if inc.label == "page":
            after = sig.page[inc.end : inc.end + 6 * 60]
            off = np.flatnonzero(~after)
            linger.append(int(off[0]) if len(off) else 6 * 60)
    slow = [i for i in m.incidents if i.label == "ticket"]
    slow_found = sum(any(i.start <= t <= i.end + GRACE for t in tickets + pages) for i in slow)
    return {
        "page_worthy": sum(i.label == "page" for i in m.incidents),
        "detected": sum(len(v) for v in detections.values()),
        "missed": missed,
        "false_pages": len(false_pages),
        "pages": len(pages),
        "ttd": detections,
        "budget_burned_before_page": burned,
        "slow_burns": len(slow),
        "minutes_firing_after_recovery": linger,
        "slow_burns_noticed": slow_found,
    }


def evaluate(months: int = 60, seed: int = 1000) -> dict[str, Any]:
    sims = [month(seed + i) for i in range(months)]
    out: dict[str, Any] = {"months": months, "slo": SLO, "strategies": {}}
    for name, strat in strategies().items():
        rows = [score(m, strat) for m in sims]
        worthy = sum(r["page_worthy"] for r in rows)
        detected = sum(r["detected"] for r in rows)
        ttd: dict[str, list[float]] = {}
        for r in rows:
            for k, v in r["ttd"].items():
                ttd.setdefault(k, []).extend(v)
        burned = [b for r in rows for b in r["budget_burned_before_page"]]
        out["strategies"][name] = {
            "recall": round(detected / worthy, 4),
            "missed": sorted({k for r in rows for k in r["missed"]}),
            "false_pages_per_month": round(sum(r["false_pages"] for r in rows) / months, 2),
            "pages_per_month": round(sum(r["pages"] for r in rows) / months, 2),
            "median_minutes_to_page": {k: statistics.median(v) for k, v in sorted(ttd.items())},
            "median_budget_burned_before_page": round(float(np.median(burned)) if burned else float("nan"), 4),
            "slow_burns_noticed": f"{sum(r['slow_burns_noticed'] for r in rows)}/{sum(r['slow_burns'] for r in rows)}",
            "median_minutes_firing_after_recovery": statistics.median(
                [x for r in rows for x in r["minutes_firing_after_recovery"]]
            ),
        }
    return out
