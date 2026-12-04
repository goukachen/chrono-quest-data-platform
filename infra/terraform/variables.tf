variable "project_id" {
  type        = string
  description = "Target GCP project ID (supply via TF_VAR_project_id or local .tfvars; never hardcode)."

  validation {
    condition     = length(trimspace(var.project_id)) > 0
    error_message = "project_id must be a non-empty GCP project ID."
  }
}

variable "region" {
  type        = string
  default     = "asia-northeast1"
  description = "Default GCP region for GCS and BigQuery resources (Tokyo)."
}

variable "environment" {
  type        = string
  default     = "dev"
  description = "Deployment environment identifier (dev, stg, or prod)."

  validation {
    condition     = contains(["dev", "stg", "prod"], var.environment)
    error_message = "environment must be one of: dev, stg, prod."
  }
}

variable "gcs_bucket_name" {
  type        = string
  default     = null
  nullable    = true
  description = "Optional globally unique GCS bucket name. Defaults to '<project_id>-chrono-quest-raw-<environment>' when null."
}

variable "gcs_storage_class" {
  type        = string
  default     = "STANDARD"
  description = "Default storage class for the raw data lake GCS bucket."

  validation {
    condition     = contains(["STANDARD", "NEARLINE", "COLDLINE", "ARCHIVE"], var.gcs_storage_class)
    error_message = "gcs_storage_class must be one of: STANDARD, NEARLINE, COLDLINE, ARCHIVE."
  }
}

variable "gcs_noncurrent_version_retention_days" {
  type        = number
  default     = 30
  description = "Number of days to retain noncurrent object versions before lifecycle deletion."

  validation {
    condition     = var.gcs_noncurrent_version_retention_days >= 1
    error_message = "gcs_noncurrent_version_retention_days must be at least 1."
  }
}

variable "gcs_force_destroy" {
  type        = bool
  default     = false
  description = "Whether to force-delete all objects (including versions) when destroying the GCS bucket."
}

variable "bq_delete_contents_on_destroy" {
  type        = bool
  default     = false
  description = "Whether to delete all tables when destroying BigQuery datasets."
}

variable "enable_apis" {
  type        = bool
  default     = true
  description = "Whether Terraform should enable required GCP APIs (BigQuery, Cloud Storage, IAM)."
}

variable "wif_pool_id" {
  type        = string
  default     = "github-pool"
  description = "Existing GCP Workload Identity Pool ID used for GitHub Actions OIDC authentication."

  validation {
    condition     = length(trimspace(var.wif_pool_id)) > 0
    error_message = "wif_pool_id must be a non-empty string."
  }
}

variable "github_repository" {
  type        = string
  default     = null
  nullable    = true
  description = "Optional GitHub repository allowed to impersonate dbt-runner via Workload Identity Federation in 'owner/repo' format (supply via TF_VAR_github_repository or local .tfvars; never hardcode)."

  validation {
    condition     = var.github_repository == null || trimspace(var.github_repository) == "" || can(regex("^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", trimspace(var.github_repository)))
    error_message = "github_repository must be in 'owner/repo' format when provided."
  }
}

variable "ai_workspace_bucket_name" {
  type        = string
  default     = null
  nullable    = true
  description = "Optional globally unique GCS bucket name for AI agent chat sessions and distilled memories. Defaults to '<project_id>-chrono-quest-ai-workspace-<environment>' when null."
}

variable "ai_workspace_session_retention_days" {
  type        = number
  default     = 90
  description = "Number of days to retain episodic chat session JSON files under chat_sessions/ before lifecycle deletion (durable memories under memory_store/ are never auto-deleted)."

  validation {
    condition     = var.ai_workspace_session_retention_days >= 7
    error_message = "ai_workspace_session_retention_days must be at least 7."
  }
}
