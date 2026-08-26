# The filter is assembled rather than hand-written, because a hand-written filter is where
# the two expensive mistakes live: forgetting that routing is write-time with no backfill,
# and silently including Data Access estate-wide.

locals {
  audit_clauses = [
    for s in var.audit_streams : (
      s == "data_access" && length(var.data_access_services) > 0
      ? "(logName:\"cloudaudit.googleapis.com%2Fdata_access\" AND protoPayload.serviceName=(${join(" OR ", [for svc in var.data_access_services : "\"${svc}\""])}))"
      : "logName:\"cloudaudit.googleapis.com%2F${s}\""
    )
  ]

  platform_clauses = [for f in var.platform_log_filters : "logName:\"${f}\""]

  assembled_filter = join("\n  OR ", concat(local.audit_clauses, local.platform_clauses))

  effective_filter = var.custom_filter != "" ? var.custom_filter : local.assembled_filter
}
