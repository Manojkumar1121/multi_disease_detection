terraform {
  required_version = ">= 1.6.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.80"
    }
  }
}

provider "aws" {
  region = var.aws_region
}

# Low-cost managed PostgreSQL database (AWS Lightsail micro_2_0 ~$15/mo)
# NOTE: Do NOT run `terraform apply` without explicit approval — creates paid AWS resources.
resource "aws_lightsail_database" "app_db" {
  relational_database_name = "${var.project_name}-db"
  availability_zone        = "${var.aws_region}a"
  blueprint_id             = "postgres_16"
  bundle_id                = "micro_2_0"
  master_database_name     = var.db_name
  master_username          = var.db_username
  master_password          = var.db_password
  publicly_accessible      = false
  apply_immediately        = false
  backup_retention_enabled = true
}

# Low-cost container hosting service (AWS Lightsail micro power ~$10/mo per node)
resource "aws_lightsail_container_service" "app" {
  name        = "${var.project_name}-svc"
  power       = var.container_power
  scale       = var.container_scale
  is_disabled = false

  tags = {
    Project     = var.project_name
    Environment = var.environment
    ManagedBy   = "terraform"
  }
}

resource "aws_lightsail_container_service_deployment_version" "app_deploy" {
  service_name = aws_lightsail_container_service.app.name

  container {
    container_name = "disease-ui"
    image          = var.ui_image

    ports = {
      "8501" = "HTTP"
    }

    environment = {
      MIN_ENSEMBLE_MACRO_F1     = "0.90"
      MLFLOW_DISABLE_AGENT_HINT = "1"
      DATABASE_URL              = "postgresql://${var.db_username}:${var.db_password}@${aws_lightsail_database.app_db.master_endpoint_address}:5432/${var.db_name}"
    }
  }

  container {
    container_name = "disease-api"
    image          = var.api_image

    ports = {
      "8000" = "HTTP"
    }

    environment = {
      MIN_ENSEMBLE_MACRO_F1     = "0.90"
      MLFLOW_DISABLE_AGENT_HINT = "1"
      API_KEY                   = var.api_key
      DATABASE_URL              = "postgresql://${var.db_username}:${var.db_password}@${aws_lightsail_database.app_db.master_endpoint_address}:5432/${var.db_name}"
    }
  }

  public_endpoint {
    container_name = "disease-ui"
    container_port = 8501

    health_check {
      healthy_threshold   = 2
      unhealthy_threshold = 3
      timeout_seconds     = 5
      interval_seconds    = 15
      path                = "/_stcore/health"
      success_codes       = "200"
    }
  }
}
