variable "region" {
  description = "AWS region."
  type        = string
}

variable "environment" {
  description = "Environment tag."
  type        = string
  default     = "dev"
}

variable "extra_tags" {
  description = "Tags added to every resource."
  type        = map(string)
  default     = {}
}

variable "name_prefix" {
  description = "Prefix for every resource name (at most 24 characters); the objects bucket name derives from it, so make it globally unique (e.g. \"acme-backupvault-dev\")."
  type        = string
}

variable "hostname" {
  description = "Public host name of the dashboard and API, e.g. backupvault-dev.example.com."
  type        = string
}

variable "certificate_arn" {
  description = "ACM certificate in the same region covering hostname."
  type        = string
}

variable "route53_zone_id" {
  description = "Hosted zone for the alias record. Null: CNAME hostname to load_balancer_dns_name yourself."
  type        = string
  default     = null
}

variable "image_tag" {
  description = "Image tag to deploy (the git commit or a release)."
  type        = string
}

variable "alarm_email" {
  description = "Alarm notification address."
  type        = string
  default     = null
}

variable "api_extra_environment" {
  description = "Extra api, worker and migrate environment (see docs/guides/configuration.md). Never secrets."
  type        = map(string)
  default     = {}
}

variable "db_instance_class" {
  description = "RDS instance class."
  type        = string
  default     = "db.t4g.small"
}

variable "cache_node_type" {
  description = "ElastiCache node type."
  type        = string
  default     = "cache.t4g.micro"
}

variable "metrics_allowed_cidrs" {
  description = "Source CIDRs allowed to scrape the api's /metrics through the load balancer."
  type        = list(string)
  default     = []
}

variable "agents_hostname" {
  description = "Host name agents on your servers use to reach the agent gateway (same load balancer and certificate as hostname), e.g. agents.backupvault-dev.example.com."
  type        = string
}

variable "backup_failure_threshold" {
  description = "Failed backup runs per 15 minutes that raise an alarm."
  type        = number
  default     = 3
}

variable "recovery_failure_threshold" {
  description = "Failed recovery tests per 15 minutes that raise an alarm."
  type        = number
  default     = 3
}

variable "ses_from_address" {
  description = "Verified SES sender address for e-mail notifications. Empty: notifications by e-mail use SMTP settings you add through api_extra_environment."
  type        = string
  default     = ""
}
