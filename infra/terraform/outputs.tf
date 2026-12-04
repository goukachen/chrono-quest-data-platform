output "gcs_bucket_name" {
  description = "Name of the versioned GCS raw data lake bucket."
  value       = google_storage_bucket.raw_data_lake.name
}

output "gcs_bucket_url" {
  description = "GCS URI of the raw data lake bucket."
  value       = google_storage_bucket.raw_data_lake.url
}

output "bigquery_dataset_ids" {
  description = "Map of BigQuery dataset IDs created for raw, staging, and analytics marts layers."
  value = {
    for k, ds in google_bigquery_dataset.datasets : k => ds.dataset_id
  }
}

output "dbt_runner_service_account_email" {
  description = "Email of the dbt-runner service account."
  value       = google_service_account.dbt_runner.email
}

output "ai_agent_reader_service_account_email" {
  description = "Email of the ai-agent-reader service account."
  value       = google_service_account.ai_agent_reader.email
}

output "dbt_runner_wif_member" {
  description = "Workload Identity Federation principalSet bound to dbt-runner when github_repository is configured."
  value       = length(google_service_account_iam_member.dbt_runner_wif_user) > 0 ? google_service_account_iam_member.dbt_runner_wif_user[0].member : null
}

output "ai_workspace_bucket_name" {
  description = "Name of the GCS AI workspace bucket for agent chat sessions and distilled memories."
  value       = google_storage_bucket.ai_workspace.name
}

output "ai_workspace_bucket_url" {
  description = "GCS URI of the AI workspace bucket."
  value       = google_storage_bucket.ai_workspace.url
}
