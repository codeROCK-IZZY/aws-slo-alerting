# Mocked provider: no AWS credentials needed and nothing is created.

mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "111122223333" }
  }
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" }
  }
  mock_resource "aws_kms_key" {
    defaults = { arn = "arn:aws:kms:us-east-1:111122223333:key/00000000-0000-0000-0000-000000000000" }
  }
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:us-east-1:111122223333:mock" }
  }
}

run "thresholds_follow_the_burn_rate_policy" {
  command = plan

  assert {
    condition     = abs(module.api_availability.thresholds["fast-burn"] - 0.0144) < 1e-9
    error_message = "fast burn must alert at 14.4x a 0.1% error budget"
  }
  assert {
    condition     = abs(module.api_availability.thresholds["medium-burn"] - 0.006) < 1e-9
    error_message = "medium burn must alert at 6x the error budget"
  }
  assert {
    condition     = abs(module.api_availability.thresholds["slow-burn"] - 0.003) < 1e-9
    error_message = "slow burn must alert at 3x the error budget"
  }
}

run "windows_and_composites" {
  command = plan

  assert {
    condition     = length(module.api_availability.composite_alarm_names) == 3
    error_message = "one composite alarm per burn-rate alert"
  }
}

run "a_100_percent_slo_is_rejected" {
  command = plan
  variables {
    slo_target = 1
  }
  expect_failures = [var.slo_target]
}

run "slo_variable_flows_into_the_thresholds" {
  command = plan
  variables {
    slo_target = 0.99
  }
  assert {
    condition     = abs(module.api_availability.thresholds["fast-burn"] - 0.144) < 1e-9
    error_message = "a 99% SLO has a 1% budget, so fast burn alerts at 14.4%"
  }
}
