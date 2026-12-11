locals {
  labels = {
    app         = var.agent_service_name
    environment = var.environment
    managed_by  = "terraform"
  }
}

resource "google_project_service" "required" {
  for_each = toset([
    "aiplatform.googleapis.com",
    "artifactregistry.googleapis.com",
    "cloudbuild.googleapis.com",
    "cloudtrace.googleapis.com",
    "logging.googleapis.com",
    "pubsub.googleapis.com",
    "run.googleapis.com",
    "secretmanager.googleapis.com",
  ])
  service            = each.value
  disable_on_destroy = false
}

# Dedicated least-privilege agent identity (no shared default compute SA).
resource "google_service_account" "agent_runtime" {
  account_id   = "${var.agent_service_name}-sa"
  display_name = "Project Admin Agent Runtime Identity"
}

resource "google_project_iam_member" "agent_roles" {
  for_each = toset([
    "roles/aiplatform.user",
    "roles/cloudtrace.agent",
    "roles/logging.logWriter",
  ])
  project = var.project_id
  role    = each.value
  member  = "serviceAccount:${google_service_account.agent_runtime.email}"
}

resource "google_artifact_registry_repository" "agent_images" {
  location      = var.region
  repository_id = var.agent_service_name
  format        = "DOCKER"
  description   = "Container images for ${var.agent_service_name}"
  labels        = local.labels

  depends_on = [google_project_service.required]
}

# Secret container only; populate values out-of-band via Secret Manager.
resource "google_secret_manager_secret" "digest_webhook" {
  secret_id = "${var.agent_service_name}-digest-webhook"
  labels    = local.labels

  replication {
    auto {}
  }

  depends_on = [google_project_service.required]
}

resource "google_secret_manager_secret_iam_member" "agent_secret_accessor" {
  secret_id = google_secret_manager_secret.digest_webhook.id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.agent_runtime.email}"
}

# Event ingestion topic + dead-letter topic for asynchronous meeting events.
resource "google_pubsub_topic" "dead_letter" {
  name   = "${var.agent_service_name}-dead-letter"
  labels = local.labels

  depends_on = [google_project_service.required]
}

resource "google_pubsub_topic" "events" {
  name   = "${var.agent_service_name}-events"
  labels = local.labels

  depends_on = [google_project_service.required]
}
