"""The alerting policy, read from the same JSON file the Terraform module uses."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

POLICY_FILE = Path(__file__).resolve().parents[2] / "infra" / "modules" / "slo_alarms" / "burn_rates.json"


@dataclass(frozen=True)
class BurnAlert:
    name: str
    severity: str  # "page" | "ticket"
    long_minutes: int
    short_minutes: int
    burn_rate: float

    def threshold(self, slo: float) -> float:
        """Error ratio above which this alert's windows are burning too fast."""
        return self.burn_rate * (1 - slo)


def load(path: Path = POLICY_FILE) -> list[BurnAlert]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [BurnAlert(**a) for a in data["alerts"]]


def budget_spent_to_fire(alert: BurnAlert, period_days: int = 30) -> float:
    """Share of the period's error budget consumed by the time the long window alone would trip."""
    return alert.burn_rate * alert.long_minutes / (period_days * 1440)
