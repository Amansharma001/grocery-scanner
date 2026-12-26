variable "email" {
  description = "Where the shopping list and budget alerts are sent"
  type        = string

  validation {
    condition     = can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", var.email))
    error_message = "Enter a valid email address."
  }
}

variable "page_origin" {
  description = "Origin of the web page allowed to call the API (no path, no trailing slash)"
  type        = string
  default     = "https://amansharma001.github.io"
}

variable "region" {
  description = "AWS region"
  type        = string
  default     = "eu-west-2"
}

variable "name" {
  description = "Prefix for resource names"
  type        = string
  default     = "grocery-scanner"
}

variable "weekly_schedule" {
  description = "When the weekly list is sent, as an EventBridge Scheduler expression"
  type        = string
  default     = "cron(0 16 ? * FRI *)"
}

variable "timezone" {
  description = "Time zone for weekly_schedule. Clock changes are handled automatically"
  type        = string
  default     = "Europe/London"
}

variable "shop_search_url" {
  description = "Search link added to each item in the email. {q} becomes the item name. Set to \"\" for no links"
  type        = string
  default     = "https://www.tesco.com/shop/en-GB/search?query={q}"
}

variable "monthly_budget_usd" {
  description = "Email a warning when the AWS account's monthly spend nears this amount"
  type        = number
  default     = 5
}
