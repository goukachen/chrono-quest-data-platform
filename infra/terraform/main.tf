locals {
  required_apis = toset([
    "bigquery.googleapis.com",
    "storage.googleapis.com",
    "iam.googleapis.com",
  ])

  gcs_bucket_name = (
    var.gcs_bucket_name != null && trimspace(var.gcs_bucket_name) != ""
    ? var.gcs_bucket_name
    : "${var.project_id}-chrono-quest-raw-${var.environment}"
  )

  ai_workspace_bucket_name = (
    var.ai_workspace_bucket_name != null && trimspace(var.ai_workspace_bucket_name) != ""
    ? var.ai_workspace_bucket_name
    : "${var.project_id}-chrono-quest-ai-workspace-${var.environment}"
  )

  bigquery_datasets = {
    raw_game_ops = {
      friendly_name = "Chrono Quest Raw Game Ops"
      description   = "Raw landing layer for game telemetry events, payment transactions, and customer support tickets."
      layer         = "raw"
      data_domain   = "game_ops"
    }
    raw_market = {
      friendly_name = "Chrono Quest Raw External Market"
      description   = "Raw landing layer for external market intelligence feeds (e.g., Apple JP App Store top grossing games)."
      layer         = "raw"
      data_domain   = "external_market"
    }
    staging = {
      friendly_name = "Chrono Quest Staging"
      description   = "1:1 cleaned and standardized models (stg_*): column renaming, JST timezone normalization, test account filtering, and currency conversion."
      layer         = "staging"
      data_domain   = "game_ops"
    }
    analytics_marts = {
      friendly_name = "Chrono Quest Analytics & AI Marts"
      description   = "Business-ready BI fact tables (fct_*) and PII-free semantic tables (mart_ai_*) for Text-to-SQL and RAG."
      layer         = "marts"
      data_domain   = "game_ops"
    }
  }

  ai_agent_project_roles = toset([
    "roles/bigquery.jobUser",
    "roles/bigquery.readSessionUser",
  ])

  enable_github_wif = var.github_repository != null && trimspace(var.github_repository) != ""
}

# ------------------------------------------------------------------------------
# Required GCP APIs
# ------------------------------------------------------------------------------
resource "google_project_service" "required_apis" {
  for_each = var.enable_apis ? local.required_apis : toset([])

  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

# ------------------------------------------------------------------------------
# GCS Raw Data Lake Bucket (Versioning + Security Baseline)
# ------------------------------------------------------------------------------
resource "google_storage_bucket" "raw_data_lake" {
  name                        = local.gcs_bucket_name
  project                     = var.project_id
  location                    = var.region
  storage_class               = var.gcs_storage_class
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = var.gcs_force_destroy

  versioning {
    enabled = true
  }

  soft_delete_policy {
    retention_duration_seconds = 604800 # 7 days
  }

  encryption {
    customer_supplied_encryption_enforcement_config {
      restriction_mode = "FullyRestricted"
    }
  }

  lifecycle_rule {
    action {
      type = "Delete"
    }
    condition {
      days_since_noncurrent_time = var.gcs_noncurrent_version_retention_days
      num_newer_versions         = 3
      with_state                 = "ARCHIVED"
    }
  }

  lifecycle_rule {
    action {
      type = "AbortIncompleteMultipartUpload"
    }
    condition {
      age = 7
    }
  }

  labels = {
    layer       = "raw_landing"
    data_domain = "game_ops"
  }

  depends_on = [google_project_service.required_apis]
}

# ------------------------------------------------------------------------------
# GCS AI Workspace Bucket (Chat Sessions + Distilled Agent Memories)
# ------------------------------------------------------------------------------
resource "google_storage_bucket" "ai_workspace" {
  name                        = local.ai_workspace_bucket_name
  project                     = var.project_id
  location                    = var.region
  storage_class               = "STANDARD"
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = var.gcs_force_destroy

  soft_delete_policy {
    retention_duration_seconds = 604800 # 7 days
  }

  encryption {
    customer_supplied_encryption_enforcement_config {
      restriction_mode = "FullyRestricted"
    }
  }

  lifecycle_rule {
    action {
      type = "Delete"
    }
    condition {
      age            = var.ai_workspace_session_retention_days
      matches_prefix = ["chat_sessions/"]
    }
  }

  lifecycle_rule {
    action {
      type = "AbortIncompleteMultipartUpload"
    }
    condition {
      age = 7
    }
  }

  labels = {
    layer       = "ai_workspace"
    data_domain = "agent_memory"
  }

  depends_on = [google_project_service.required_apis]
}

# ------------------------------------------------------------------------------
# BigQuery Layered Datasets (raw_game_ops, raw_market, staging, analytics_marts)
# ------------------------------------------------------------------------------
resource "google_bigquery_dataset" "datasets" {
  for_each = local.bigquery_datasets

  dataset_id                 = each.key
  project                    = var.project_id
  location                   = var.region
  friendly_name              = each.value.friendly_name
  description                = each.value.description
  delete_contents_on_destroy = var.bq_delete_contents_on_destroy

  labels = {
    layer       = each.value.layer
    data_domain = each.value.data_domain
  }

  depends_on = [google_project_service.required_apis]
}

# ------------------------------------------------------------------------------
# Least-Privilege Service Accounts (No static JSON keys created)
# ------------------------------------------------------------------------------
resource "google_service_account" "dbt_runner" {
  account_id   = "dbt-runner"
  project      = var.project_id
  display_name = "Chrono Quest dbt Runner"
  description  = "Service account for ingestion and dbt ELT pipelines with read/write access limited to raw_game_ops, raw_market, staging, and analytics_marts."

  depends_on = [google_project_service.required_apis]
}

resource "google_service_account" "ai_agent_reader" {
  account_id   = "ai-agent-reader"
  project      = var.project_id
  display_name = "Chrono Quest AI Agent Reader"
  description  = "Service account for generative AI / Text-to-SQL / RAG clients with read-only access strictly scoped to analytics_marts."

  depends_on = [google_project_service.required_apis]
}

# ------------------------------------------------------------------------------
# IAM Bindings: dbt-runner
# ------------------------------------------------------------------------------
resource "google_bigquery_dataset_iam_member" "dbt_runner_data_editor" {
  for_each = google_bigquery_dataset.datasets

  project    = var.project_id
  dataset_id = each.value.dataset_id
  role       = "roles/bigquery.dataEditor"
  member     = "serviceAccount:${google_service_account.dbt_runner.email}"
}

resource "google_project_iam_member" "dbt_runner_job_user" {
  project = var.project_id
  role    = "roles/bigquery.jobUser"
  member  = "serviceAccount:${google_service_account.dbt_runner.email}"
}

resource "google_storage_bucket_iam_member" "dbt_runner_gcs_viewer" {
  bucket = google_storage_bucket.raw_data_lake.name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:${google_service_account.dbt_runner.email}"
}

data "google_project" "current" {
  count = local.enable_github_wif ? 1 : 0

  project_id = var.project_id
}

resource "google_service_account_iam_member" "dbt_runner_wif_user" {
  count = local.enable_github_wif ? 1 : 0

  service_account_id = google_service_account.dbt_runner.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/projects/${data.google_project.current[0].number}/locations/global/workloadIdentityPools/${trimspace(var.wif_pool_id)}/attribute.repository/${trimspace(var.github_repository)}"
}

# ------------------------------------------------------------------------------
# IAM Bindings: ai-agent-reader (analytics_marts read-only + query/read jobs)
# ------------------------------------------------------------------------------
resource "google_bigquery_dataset_iam_member" "ai_agent_marts_viewer" {
  project    = var.project_id
  dataset_id = google_bigquery_dataset.datasets["analytics_marts"].dataset_id
  role       = "roles/bigquery.dataViewer"
  member     = "serviceAccount:${google_service_account.ai_agent_reader.email}"
}

resource "google_project_iam_member" "ai_agent_project_roles" {
  for_each = local.ai_agent_project_roles

  project = var.project_id
  role    = each.value
  member  = "serviceAccount:${google_service_account.ai_agent_reader.email}"
}

resource "google_storage_bucket_iam_member" "ai_agent_workspace_object_user" {
  bucket = google_storage_bucket.ai_workspace.name
  role   = "roles/storage.objectUser"
  member = "serviceAccount:${google_service_account.ai_agent_reader.email}"
}
