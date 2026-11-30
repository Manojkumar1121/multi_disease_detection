# Terraform IaC — Low-Cost AWS Lightsail Target

> [!WARNING]
> **Cost & Approval Guard:** Running `terraform apply` creates paid AWS resources
> (~$25/month estimated: `micro` Lightsail container ~$10/mo + `micro_2_0` PostgreSQL ~$15/mo).
> **Do NOT run `terraform apply` without explicit project approval.**

## Local Validation (Free, No AWS Credentials Required)
```bash
cd terraform
terraform fmt -check -recursive
terraform init -backend=false
terraform validate
```

## Planned Deployment (Only When Approved)
```bash
export TF_VAR_db_password="<strong-password>"
export TF_VAR_api_key="<strong-api-key>"
terraform init
terraform plan -var-file=terraform.tfvars
# Only after inspecting the plan and approving cost:
terraform apply -var-file=terraform.tfvars
```

## Cleanup / Destroy
```bash
terraform destroy -var-file=terraform.tfvars
```
