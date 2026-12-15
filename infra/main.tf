# Example: SLO alerts for an API Gateway HTTP API (5xx responses over all requests), with encrypted SNS
# topics for pages and tickets.

terraform {
  required_version = ">= 1.9"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.80"
    }
  }
}

provider "aws" {
  region = var.region
}

variable "region" {
  type    = string
  default = "us-east-1"
}

variable "api_id" {
  description = "The HTTP API whose availability is measured."
  type        = string
  default     = "abc123"
}

variable "slo_target" {
  type    = number
  default = 0.999
  validation {
    condition     = var.slo_target >= 0.9 && var.slo_target < 1
    error_message = "slo_target must be at least 0.9 and below 1 (a 100% objective has no error budget)."
  }
}

variable "oncall_email" {
  description = "Where pages go (in production, an incident tool's SNS endpoint)."
  type        = string
  default     = "oncall@example.com"
}

data "aws_caller_identity" "current" {}

data "aws_iam_policy_document" "sns_key" {
  #checkov:skip=CKV_AWS_109:In a key policy, Resource "*" means this key only.
  #checkov:skip=CKV_AWS_111:In a key policy, Resource "*" means this key only.
  #checkov:skip=CKV_AWS_356:In a key policy, Resource "*" means this key only.
  statement {
    sid       = "AccountAdministers"
    actions   = ["kms:*"]
    resources = ["*"]
    principals {
      type        = "AWS"
      identifiers = ["arn:aws:iam::${data.aws_caller_identity.current.account_id}:root"]
    }
  }
  statement {
    sid       = "CloudWatchPublishes"
    actions   = ["kms:Decrypt", "kms:GenerateDataKey*"]
    resources = ["*"]
    principals {
      type        = "Service"
      identifiers = ["cloudwatch.amazonaws.com"]
    }
  }
}

resource "aws_kms_key" "sns" {
  description         = "SLO alert topics"
  enable_key_rotation = true
  policy              = data.aws_iam_policy_document.sns_key.json
}

resource "aws_sns_topic" "page" {
  name              = "slo-page"
  kms_master_key_id = aws_kms_key.sns.arn
}

resource "aws_sns_topic" "ticket" {
  name              = "slo-ticket"
  kms_master_key_id = aws_kms_key.sns.arn
}

resource "aws_sns_topic_subscription" "oncall" {
  topic_arn = aws_sns_topic.page.arn
  protocol  = "email"
  endpoint  = var.oncall_email
}

module "api_availability" {
  source     = "./modules/slo_alarms"
  name       = "orders-api-availability"
  slo_target = var.slo_target
  errors = {
    namespace   = "AWS/ApiGateway"
    metric_name = "5xx"
    dimensions  = { ApiId = var.api_id, Stage = "$default" }
  }
  total = {
    namespace   = "AWS/ApiGateway"
    metric_name = "Count"
    dimensions  = { ApiId = var.api_id, Stage = "$default" }
  }
  page_topic_arns   = [aws_sns_topic.page.arn]
  ticket_topic_arns = [aws_sns_topic.ticket.arn]
  tags              = { service = "orders-api", slo = "availability" }
}

output "alert_thresholds" {
  value = module.api_availability.thresholds
}
