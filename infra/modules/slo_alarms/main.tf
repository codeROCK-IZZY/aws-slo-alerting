# Multi-window, multi-burn-rate SLO alerts as CloudWatch composite alarms.
# For every alert in burn_rates.json: one metric alarm on the long window, one on the short window (both
# on the error ratio computed with metric math), and a composite alarm that notifies only when BOTH are in
# ALARM. The child alarms have no actions, so only the composite pages or opens a ticket.

terraform {
  required_version = ">= 1.9"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.80"
    }
  }
}

locals {
  policy = jsondecode(file("${path.module}/burn_rates.json"))
  alerts = { for a in local.policy.alerts : a.name => a }
  windows = merge([
    for name, a in local.alerts : {
      "${name}-long"  = { alert = name, minutes = a.long_minutes, burn_rate = a.burn_rate }
      "${name}-short" = { alert = name, minutes = a.short_minutes, burn_rate = a.burn_rate }
    }
  ]...)
  error_budget = 1 - var.slo_target
}

resource "aws_cloudwatch_metric_alarm" "window" {
  #checkov:skip=CKV_AWS_319:Deliberate: child alarms only feed the composite alarm, which notifies. Actions here would double-page.
  for_each = local.windows

  alarm_name          = "${var.name}-${each.key}"
  alarm_description   = "Error ratio over ${each.value.minutes} min above ${each.value.burn_rate}x the error budget of a ${var.slo_target * 100}% SLO. Part of the ${each.value.alert} composite alarm; notifies nothing on its own."
  comparison_operator = "GreaterThanThreshold"
  threshold           = each.value.burn_rate * local.error_budget
  evaluation_periods  = 1
  datapoints_to_alarm = 1
  treat_missing_data  = "notBreaching"
  actions_enabled     = false

  metric_query {
    id = "errors"
    metric {
      namespace   = var.errors.namespace
      metric_name = var.errors.metric_name
      dimensions  = var.errors.dimensions
      stat        = "Sum"
      period      = each.value.minutes * 60
    }
  }
  metric_query {
    id = "total"
    metric {
      namespace   = var.total.namespace
      metric_name = var.total.metric_name
      dimensions  = var.total.dimensions
      stat        = "Sum"
      period      = each.value.minutes * 60
    }
  }
  metric_query {
    id          = "ratio"
    expression  = "IF(total > 0, errors / total, 0)"
    label       = "error ratio (${each.value.minutes} min)"
    return_data = true
  }

  tags = var.tags
}

resource "aws_cloudwatch_composite_alarm" "burn" {
  for_each = local.alerts

  alarm_name        = "${var.name}-${each.key}"
  alarm_description = "${title(each.value.severity)}: the ${var.name} SLO (${var.slo_target * 100}%) is burning error budget at ${each.value.burn_rate}x over both ${each.value.long_minutes} and ${each.value.short_minutes} minutes. Runbook: ${var.runbook_url}"
  alarm_rule        = "ALARM(\"${aws_cloudwatch_metric_alarm.window["${each.key}-long"].alarm_name}\") AND ALARM(\"${aws_cloudwatch_metric_alarm.window["${each.key}-short"].alarm_name}\")"
  alarm_actions     = each.value.severity == "page" ? var.page_topic_arns : var.ticket_topic_arns
  ok_actions        = each.value.severity == "page" ? var.page_topic_arns : var.ticket_topic_arns
  actions_enabled   = true

  tags = var.tags
}
