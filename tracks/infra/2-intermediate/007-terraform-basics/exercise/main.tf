# TODO: a `terraform` block with
#   - required_version = ">= 1.5.0"
#   - required_providers for hashicorp/random (~> 3.6) and hashicorp/local (~> 2.5)

# TODO: resource "random_pet" "service" with prefix = var.environment, length = 2

# TODO: resource "random_password" "db" (length 24, special = false)

# TODO: resource "local_file" "config"
#   filename = "${path.module}/out/${var.environment}.env"
#   content  = SERVICE_NAME=<pet id>, ENVIRONMENT=<env>, REPLICAS=<replicas> (one per line)
#   file_permission = "0640"

# TODO: resource "local_sensitive_file" "db_password" holding the generated password,
#   filename "${path.module}/out/${var.environment}.db-password", file_permission "0600"
