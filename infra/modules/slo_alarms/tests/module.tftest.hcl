# Tests of the module on its own (mocked provider).

mock_provider "aws" {}

variables {
  name              = "svc"
  slo_target        = 0.999
  errors            = { namespace = "AWS/ApiGateway", metric_name = "5xx", dimensions = { ApiId = "a" } }
  total             = { namespace = "AWS/ApiGateway", metric_name = "Count", dimensions = { ApiId = "a" } }
  page_topic_arns   = ["arn:aws:sns:us-east-1:111122223333:page"]
  ticket_topic_arns = ["arn:aws:sns:us-east-1:111122223333:ticket"]
}

run "child_alarms_match_their_windows" {
  command = plan

  assert {
    condition     = one([for q in aws_cloudwatch_metric_alarm.window["fast-burn-long"].metric_query : one(q.metric).period if q.id == "errors"]) == 3600
    error_message = "the fast-burn long window is one hour"
  }
  assert {
    condition     = one([for q in aws_cloudwatch_metric_alarm.window["fast-burn-short"].metric_query : one(q.metric).period if q.id == "errors"]) == 300
    error_message = "the fast-burn short window is five minutes"
  }
  assert {
    condition     = one([for q in aws_cloudwatch_metric_alarm.window["slow-burn-long"].metric_query : one(q.metric).period if q.id == "errors"]) == 86400
    error_message = "the slow-burn long window is one day (the CloudWatch maximum)"
  }
  assert {
    condition     = alltrue([for a in aws_cloudwatch_metric_alarm.window : a.actions_enabled == false])
    error_message = "child alarms must not notify on their own"
  }
  assert {
    condition     = alltrue([for a in aws_cloudwatch_metric_alarm.window : a.treat_missing_data == "notBreaching"])
    error_message = "no traffic must not page"
  }
}

run "composites_require_both_windows_and_route_by_severity" {
  command = plan

  assert {
    condition     = aws_cloudwatch_composite_alarm.burn["fast-burn"].alarm_rule == "ALARM(\"svc-fast-burn-long\") AND ALARM(\"svc-fast-burn-short\")"
    error_message = "the composite must require both windows"
  }
  assert {
    condition     = aws_cloudwatch_composite_alarm.burn["fast-burn"].alarm_actions == toset(["arn:aws:sns:us-east-1:111122223333:page"])
    error_message = "fast burn pages"
  }
  assert {
    condition     = aws_cloudwatch_composite_alarm.burn["slow-burn"].alarm_actions == toset(["arn:aws:sns:us-east-1:111122223333:ticket"])
    error_message = "slow burn opens a ticket"
  }
}
