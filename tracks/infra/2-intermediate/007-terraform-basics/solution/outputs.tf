output "service_name" {
  value = random_pet.service.id
}

output "config_path" {
  value = local_file.config.filename
}

output "db_password" {
  value     = random_password.db.result
  sensitive = true # hidden in plan/apply output (but still plain text in state)
}
