output "api_url" {
  description = "Paste into the page under Share with household"
  value       = aws_apigatewayv2_api.app.api_endpoint
}

output "household_key" {
  description = "Show it with: terraform output -raw household_key"
  value       = random_password.key.result
  sensitive   = true
}
