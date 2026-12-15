variable "name" {
  description = "Service or SLO name, used as the alarm name prefix."
  type        = string
}

variable "slo_target" {
  description = "Availability objective, e.g. 0.999 for 99.9%."
  type        = number
  validation {
    condition     = var.slo_target >= 0.9 && var.slo_target < 1
    error_message = "slo_target must be at least 0.9 and below 1 (a 100% objective has no error budget)."
  }
}

variable "errors" {
  description = "The metric that counts failed requests."
  type = object({
    namespace   = string
    metric_name = string
    dimensions  = map(string)
  })
}

variable "total" {
  description = "The metric that counts all requests."
  type = object({
    namespace   = string
    metric_name = string
    dimensions  = map(string)
  })
}

variable "page_topic_arns" {
  description = "SNS topics that page the on-call engineer."
  type        = list(string)
}

variable "ticket_topic_arns" {
  description = "SNS topics that open a ticket for working hours."
  type        = list(string)
}

variable "runbook_url" {
  type    = string
  default = "https://example.com/runbooks/slo-burn"
}

variable "tags" {
  type    = map(string)
  default = {}
}
