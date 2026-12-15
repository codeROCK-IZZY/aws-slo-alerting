import json

import numpy as np
import pytest

from slo.alarms import burn_rate, events, static, window_ratio
from slo.evaluate import score
from slo.policy import POLICY_FILE, budget_spent_to_fire, load
from slo.simulate import Incident, Month, month


def test_policy_is_the_file_terraform_reads() -> None:
    assert "burn_rates.json" in (POLICY_FILE.parent / "main.tf").read_text()
    alerts = load()
    assert [a.name for a in alerts] == [a["name"] for a in json.loads(POLICY_FILE.read_text())["alerts"]]


def test_fast_burn_math_matches_the_workbook() -> None:
    fast = load()[0]
    assert fast.threshold(0.999) == pytest.approx(0.0144)
    assert budget_spent_to_fire(fast) == pytest.approx(0.02)  # 2% of a 30-day budget in one hour


def test_window_ratio() -> None:
    errors = np.array([0, 0, 10, 0])
    requests = np.array([100, 100, 100, 100])
    assert window_ratio(errors, requests, 2).tolist() == pytest.approx([0, 0, 0.05, 0.05])


def test_events_merge_flapping() -> None:
    sig = np.zeros(100, dtype=bool)
    sig[10:12] = True
    sig[20:22] = True  # re-fires 8 minutes later: same notification
    sig[60:61] = True  # much later: a new one
    assert events(sig) == [10, 60]


def flat_month(rate_at: dict[slice, float], minutes: int = 3 * 1440) -> Month:
    req = np.full(minutes, 600)
    rate = np.full(minutes, 0.0003)
    for s, r in rate_at.items():
        rate[s] = r
    errors = (req * rate).astype(np.int64)
    return Month(req, errors, [])


def test_burn_rate_pages_an_outage_quickly_and_ignores_a_blip() -> None:
    s = burn_rate(load(), 0.999)
    outage = flat_month({slice(2000, 2020): 1.0})
    assert events(s(outage.errors, outage.requests).page)[0] - 2000 <= 1
    blip = flat_month({slice(2000, 2001): 0.3})
    assert events(s(blip.errors, blip.requests).page) == []


def test_short_window_lets_the_alert_clear_after_recovery() -> None:
    m = flat_month({slice(2000, 2030): 0.5})
    multi = burn_rate(load(), 0.999)(m.errors, m.requests).page
    assert not multi[2030 + 35]  # every short window (at most 30 min) has recovered
    long_only = window_ratio(m.errors, m.requests, 60)[2030 + 35] > 0.0144
    assert long_only  # the one-hour window alone would still be firing


def test_static_threshold_pages_on_noise() -> None:
    m = flat_month({slice(2000, 2001): 0.3})
    assert events(static(0.05, 1)(m.errors, m.requests).page) == [2000]


def test_score_attributes_pages_to_incidents() -> None:
    m = flat_month({slice(2000, 2020): 1.0})
    m.incidents.append(Incident("full outage", 2000, 20, 1.0, "page"))
    r = score(m, burn_rate(load(), 0.999))
    assert r["detected"] == 1 and r["false_pages"] == 0


def test_simulated_month_is_reproducible_and_labelled() -> None:
    a, b = month(5), month(5)
    assert (a.errors == b.errors).all()
    assert {i.label for i in a.incidents} == {"page", "ticket", "none"}
