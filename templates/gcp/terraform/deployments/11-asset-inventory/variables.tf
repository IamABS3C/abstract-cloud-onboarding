variable "org_id" { type = string }
variable "log_project" { type = string }

variable "remote_state_bucket" {
  description = "GCS bucket holding 01-organization's state. Set this and Abstract's identity is READ rather than retyped. Empty falls back to subscriber_service_account_email."
  type        = string
  default     = ""
}

variable "remote_state_prefix" {
  type    = string
  default = "01-organization"
}

variable "subscriber_service_account_email" {
  description = "Fallback when remote_state_bucket is empty. From 01-organization's abstract_onboarding output."
  type        = string
  default     = ""
}

variable "content_type" {
  description = "IAM_POLICY (default, highest security value) | RESOURCE | ORG_POLICY | ACCESS_POLICY | OS_INVENTORY | RELATIONSHIP"
  type        = string
  default     = "IAM_POLICY"
}

variable "asset_types" {
  description = "Asset types to watch. Empty means everything and requires acknowledge_all_asset_types."
  type        = list(string)
  default = [
    "cloudresourcemanager.googleapis.com/Project",
    "cloudresourcemanager.googleapis.com/Folder",
    "iam.googleapis.com/ServiceAccount",
    "iam.googleapis.com/ServiceAccountKey",
    "storage.googleapis.com/Bucket",
    "compute.googleapis.com/Firewall",
  ]
}

variable "acknowledge_all_asset_types" {
  type    = bool
  default = false
}

variable "retention_days" {
  type    = number
  default = 7
}

variable "labels" {
  type    = map(string)
  default = {}
}
