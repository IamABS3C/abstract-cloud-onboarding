terraform {
  required_version = ">= 1.5"
  required_providers {
    google = { source = "hashicorp/google", version = "~> 6.0" }
  }
}
resource "google_pubsub_topic" "this" {
  project = var.project_id
  name    = var.topic_name
}
output "topic_id" { value = google_pubsub_topic.this.id }
