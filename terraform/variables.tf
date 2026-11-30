variable "aws_region" {
  description = "AWS region for the low-cost Lightsail deployment"
  type        = string
  default     = "us-east-1"
}

variable "project_name" {
  description = "Base name prefix for Lightsail resources"
  type        = string
  default     = "multi-disease"
}

variable "environment" {
  description = "Deployment environment label"
  type        = string
  default     = "dev"
}

variable "container_power" {
  description = "Lightsail container node power tier (nano=$7/mo, micro=$10/mo)"
  type        = string
  default     = "micro"
}

variable "container_scale" {
  description = "Number of container service nodes"
  type        = number
  default     = 1
}

variable "ui_image" {
  description = "Immutable GHCR image tag for Streamlit UI"
  type        = string
  default     = "ghcr.io/manojkumar1121/multi_disease_detection:latest"
}

variable "api_image" {
  description = "Immutable GHCR image tag for FastAPI service"
  type        = string
  default     = "ghcr.io/manojkumar1121/multi_disease_detection-api:latest"
}

variable "db_name" {
  description = "PostgreSQL database name"
  type        = string
  default     = "multi_disease"
}

variable "db_username" {
  description = "PostgreSQL master username"
  type        = string
  default     = "appuser"
}

variable "db_password" {
  description = "PostgreSQL master password (supply via TF_VAR_db_password, never commit)"
  type        = string
  sensitive   = true
}

variable "api_key" {
  description = "Bearer token for POST /predict (supply via TF_VAR_api_key, never commit)"
  type        = string
  sensitive   = true
}
