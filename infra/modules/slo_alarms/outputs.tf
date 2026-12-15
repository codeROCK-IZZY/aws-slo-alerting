output "composite_alarm_names" {
  value = { for k, a in aws_cloudwatch_composite_alarm.burn : k => a.alarm_name }
}

output "thresholds" {
  description = "Error-ratio threshold per alert."
  value       = { for k, a in local.alerts : k => a.burn_rate * local.error_budget }
}
