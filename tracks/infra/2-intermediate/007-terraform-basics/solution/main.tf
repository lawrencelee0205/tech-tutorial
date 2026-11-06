terraform {
  required_version = ">= 1.5.0"

  # Pin providers: an unpinned provider can change behaviour under you.
  required_providers {
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
    local = {
      source  = "hashicorp/local"
      version = "~> 2.5"
    }
  }
}

# A stable, human-friendly name. It only changes if its inputs change.
resource "random_pet" "service" {
  prefix = var.environment
  length = 2
}

# Generated secret: it ends up in the state file in plain text!
resource "random_password" "db" {
  length  = 24
  special = false
}

# Stand-in for "real" infrastructure: a config file on disk.
resource "local_file" "config" {
  filename        = "${path.module}/out/${var.environment}.env"
  file_permission = "0640"
  content         = <<-EOT
    SERVICE_NAME=${random_pet.service.id}
    ENVIRONMENT=${var.environment}
    REPLICAS=${var.replicas}
  EOT
}

resource "local_sensitive_file" "db_password" {
  filename        = "${path.module}/out/${var.environment}.db-password"
  file_permission = "0600"
  content         = random_password.db.result
}
