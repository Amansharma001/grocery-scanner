# Grocery scanner

Scan a barcode with your phone when something runs out and it joins a shopping list. Optionally, share one list across the household and get it by email every Friday at 4pm.

```
Phone -> CloudFront -> S3 (page)
                    -> /api/* -> API Gateway -> Lambda -> DynamoDB
         EventBridge Scheduler -> Lambda -> SNS email
```

The page also works by itself, keeping the list on the phone. The key is only needed for sharing and email.

## Deploy

You need Terraform 1.10+, a Route 53 hosted zone, an S3 bucket for Terraform state, and AWS credentials (`aws sts get-caller-identity` should show the right account).

```sh
cd infra
cp terraform.tfvars.example terraform.tfvars   # your email and account ID
cp backend.hcl.example backend.hcl             # your state bucket
terraform init -backend-config=backend.hcl
terraform plan -out=tf.tfplan
terraform apply tf.tfplan
```

1. Open the AWS confirmation email and confirm, or no lists will arrive.
2. Get the household key: `terraform output -raw household_key`
3. On each phone, open the site, tap **Share with household** and enter the key.

To publish a change to the page, edit `index.html` and run `terraform apply` again.

To remove everything, including the stored list: `terraform destroy`

## Security

- Every API call needs the household key. Lambda only holds its SHA-256 hash.
- The key is in the Terraform state and on each connected phone. State is in a private S3 bucket, and `.tfvars` and `backend.hcl` are ignored by git.
- To replace the key: `terraform apply -replace=random_password.key`, then reconnect each phone.
- The S3 bucket is private and only this CloudFront distribution can read it.
- Lambda can only use its own table, topic and logs. Requests are rate limited, and a budget alert emails you near $5 a month.

## Tests

```sh
pip install -r tests/requirements.txt
python -m pytest tests
```

Product names come from [Open Food Facts](https://world.openfoodfacts.org).
