output "agent_service_account_email" {
  description = "Dedicated least-privilege runtime service account."
  value       = google_service_account.agent_runtime.email
}

output "artifact_registry_repository" {
  description = "Docker repository storing agent images."
  value       = google_artifact_registry_repository.agent_images.id
}

output "digest_webhook_secret_name" {
  description = "Secret Manager secret ID for the stakeholder digest webhook."
  value       = google_secret_manager_secret.digest_webhook.secret_id
}

output "events_topic_name" {
  description = "Pub/Sub topic for incoming meeting/project events."
  value       = google_pubsub_topic.events.name
}

output "dead_letter_topic_name" {
  description = "Dead-letter Pub/Sub topic capturing failed deliveries."
  value       = google_pubsub_topic.dead_letter.name
}
