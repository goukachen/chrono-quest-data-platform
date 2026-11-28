terraform {
  required_version = ">= 1.5.0"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 7.0"
    }
  }

  # Remote state backend template (recommended for staging/prod).
  # Pass bucket/prefix dynamically via -backend-config to avoid hardcoding project/bucket names:
  #   terraform init -backend-config="bucket=<STATE_BUCKET>" -backend-config="prefix=chrono-quest/infra/<ENV>"
  # backend "gcs" {}
}

provider "google" {
  project = var.project_id
  region  = var.region

  # Authentication uses Application Default Credentials (ADC) or Workload Identity Federation.
  # Never hardcode project IDs or JSON service account keys.
  default_labels = {
    project    = "chrono-quest"
    env        = var.environment
    managed_by = "terraform"
  }
}
