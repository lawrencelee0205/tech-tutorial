variable "environment" {
  type        = string
  description = "Deployment environment: dev, staging or prod."
  # TODO: a validation block that only allows dev, staging or prod
}

# TODO: variable "replicas" (type number, default 2)
