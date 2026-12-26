output "site_url" {
  description = "Address of the shopping list"
  value       = "https://${var.domain}"
}

output "household_key" {
  description = "Show it with: terraform output -raw household_key"
  value       = random_password.key.result
  sensitive   = true
}
