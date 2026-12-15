# AWS SLO Alerting

Page people when an SLO is actually at risk, not every time a graph twitches. This repository
implements **multi-window, multi-burn-rate alerting** (the method from Google's *Site Reliability
Workbook*) as **CloudWatch composite alarms in Terraform**, and proves the trade-offs with a simulator:
60 months of per-minute traffic with outages, partial failures, slow burns and harmless blips, scored
against the static-threshold alarms most teams start with.

[![CI](https://github.com/codeROCK-IZZY/aws-slo-alerting/actions/workflows/ci.yml/badge.svg)](https://github.com/codeROCK-IZZY/aws-slo-alerting/actions/workflows/ci.yml)

**Stack:** Terraform (reusable module, `terraform test` with mocked providers) · AWS CloudWatch metric
math and composite alarms · SNS with KMS · Python 3.12+ · NumPy · pytest · ruff · mypy (strict) ·
Checkov · GitHub Actions

![One partial failure: the error ratio, and when each alerting strategy fires and pages](docs/images/partial-failure.svg)

*A partial failure (4.7% errors for almost 5 hours). Burn-rate alerting pages once and clears about
half an hour after recovery. A long window on its own keeps firing for hours after the problem is fixed.
"Above 5% for 1 minute" flaps on and off the whole time.*

## The problem

Alerts on raw error rate are either too sensitive (pages for every 60-second blip, so people stop
reading them) or too slow (a steady 0.4% error rate never crosses the line, but it quietly spends the
whole month's error budget). Error-budget burn rate fixes both. Alert on *how fast* the budget is being
spent, over a long window (is it significant?) and a short window (is it still happening?).

## How it works

| alert | severity | windows | fires when the error ratio over both windows exceeds | budget gone when it fires |
|---|---|---|---|---|
| fast burn | page | 1 h and 5 min | 14.4 x budget (1.44% for 99.9%) | 2% |
| medium burn | page | 6 h and 30 min | 6 x budget (0.6%) | 5% |
| slow burn | ticket | 1 day and 2 h | 3 x budget (0.3%) | 10% |

- **One policy, two consumers.** [`burn_rates.json`](infra/modules/slo_alarms/burn_rates.json) is read
  by the Terraform module (`jsondecode(file(...))`) and by the simulator, so the evaluated policy is the
  deployed one.
- **Composite alarms.** For each alert the module creates two metric alarms (long and short window) on
  the error ratio computed with metric math (`IF(total > 0, errors / total, 0)`), with actions disabled,
  and one composite alarm `ALARM(long) AND ALARM(short)` that pages (SNS) or opens a ticket.
- **Reusable module.** Point it at any error and request-count metrics (API Gateway, ALB, custom). The
  example wires it to an HTTP API's `5xx` and `Count` with KMS-encrypted SNS topics.
- **CloudWatch constraints respected.** An alarm's evaluation range is at most one day, so the workbook's
  3-day ticket window is left out (and documented). No traffic means not breaching, so quiet nights do
  not page.

## Results

From `slo eval` ([full report](eval/reports/evaluation.md)): 60 simulated months of a 99.9% SLO. Each
month has 3 page-worthy incidents, 1 slow burn and 5 noise events.

| strategy | incidents paged | false pages / month | slow burns noticed | firing after recovery |
|---|---|---|---|---|
| **multi-window burn rate (this project)** | **100%** | **0** | **60 / 60** | **29 min** |
| burn rate, long window only | 100% | 0 | 59 / 60 | 350 min |
| static: > 5% for 1 min | 100% | 3 | 0 / 60 | 0 min |
| static: > 1% for 5 min | 100% | 5 | 41 / 60 | 4 min |
| static: > SLO (0.1%) for 10 min | 92.8% | 157 | 56 / 60 | 9 min |

**The trade-off, stated plainly.** Burn-rate alerting is not faster. Static thresholds page the moment
errors appear; burn-rate alerting pages a full outage within a minute, a major failure in about
3 minutes, but a 5% partial failure only after about 15 minutes, by which point about 1.4% of the
month's budget is gone. In exchange there are **zero false pages** and every slow burn is caught. The
"alert above the SLO" option shows the worst failure mode: 157 pages a month, and real incidents missed
because the alarm was already firing when they started.

## Run it

```bash
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
slo eval --gate                                    # report and chart
pytest
cd infra && terraform init -backend=false && terraform test             # 4 tests, mocked AWS
cd modules/slo_alarms && terraform init -backend=false && terraform test   # 2 module tests
```

Use the module:

```hcl
module "checkout_availability" {
  source            = "./modules/slo_alarms"
  name              = "checkout-availability"
  slo_target        = 0.999
  errors            = { namespace = "AWS/ApplicationELB", metric_name = "HTTPCode_Target_5XX_Count", dimensions = { LoadBalancer = "app/checkout/123" } }
  total             = { namespace = "AWS/ApplicationELB", metric_name = "RequestCount", dimensions = { LoadBalancer = "app/checkout/123" } }
  page_topic_arns   = [aws_sns_topic.page.arn]
  ticket_topic_arns = [aws_sns_topic.ticket.arn]
}
```

## Known limitations

- **Simulated traffic.** The incidents are synthetic and labelled by their budget impact. Real traffic
  has correlated failures, partial regional outages and traffic drops during incidents.
- **Evaluation timing is idealised.** The simulator evaluates every minute; CloudWatch evaluates an
  alarm at the end of each period, so a 6-hour window can lag by up to one period. A common refinement
  is shorter periods over several evaluation periods (for example 12 x 5 minutes) for the long windows.
- **Availability only.** Latency SLOs (for example p99 under 300 ms) need a "good events" metric (count
  of requests under the threshold); the same module works once that metric exists.
- **No 3-day ticket window** because of the one-day alarm evaluation limit; a scheduled Lambda or
  CloudWatch Metrics Insights query would be the way to add it.

## License

MIT
