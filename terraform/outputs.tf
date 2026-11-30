output "public_url" {
  description = "Public HTTPS URL assigned by AWS Lightsail Container Service"
  value       = aws_lightsail_container_service.app.url
}

output "database_endpoint" {
  description = "Private endpoint address of the managed PostgreSQL instance"
  value       = aws_lightsail_database.app_db.master_endpoint_address
}
