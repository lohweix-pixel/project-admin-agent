variable "project_id" {
  description = "Google Cloud project ID hosting the Project Admin Agent."
  type        = string
}

variable "region" {
  description = "Primary Google Cloud region."
  type        = string
  default     = "us-central1"
}

variable "agent_service_name" {
  description = "Base name applied to service account, repository, and messaging resources."
  type        = string
  default     = "project-admin-agent"
}

variable "environment" {
  description = "Deployment environment label (dev, staging, prod)."
  type        = string
  default     = "dev"
}
