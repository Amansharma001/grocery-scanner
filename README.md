# Grocery scanner

Scan a barcode with your phone when something runs out and it joins a shopping list. Optionally, share one list across the household and get it by email every Friday at 4pm.

```
Phone page (GitHub Pages) -> API Gateway -> Lambda -> DynamoDB
                    EventBridge Scheduler -> Lambda -> SNS email
```

The page works by itself, keeping the list on the phone. The AWS backend is only needed for sharing and email.

## Deploy the backend

You need Terraform 1.9+ and AWS credentials (`aws sts get-caller-identity` should work).

```sh
cd infra
cp terraform.tfvars.example terraform.tfvars   # put your email in it
terraform init
terraform plan
terraform apply
```

1. Open the AWS confirmation email and confirm, or no lists will arrive.
2. Get the connection details: `terraform output api_url` and `terraform output -raw household_key`
3. On each phone, open the page, tap **Share with household** and enter both.

To remove everything, including the stored list: `terraform destroy`

## Security

- Every API call needs the household key. Lambda only holds its SHA-256 hash.
- The key is in the Terraform state and on each connected phone. State and `.tfvars` files are ignored by git. Never commit them.
- To replace the key: `terraform apply -replace=random_password.key`, then reconnect each phone.
- Lambda can only use its own table, topic and logs. Requests are rate limited, and a budget alert emails you near $5 a month.

## Tests

```sh
pip install -r tests/requirements.txt
python -m pytest tests
```

Product names come from [Open Food Facts](https://world.openfoodfacts.org).
