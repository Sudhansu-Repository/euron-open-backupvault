# Deploy to AWS

> The project checks this Terraform and runs `aws-dev` against an emulator. It has not been
> applied to a real account. Review every resource, the cost and the plan before you apply.

`aws-dev`: two zones, one NAT gateway, single-AZ database, one worker. `aws-prod`: three zones,
NAT per zone, Multi-AZ database with deletion protection, cache replica, two workers, longer
retention.

## You need

Terraform 1.10 or newer, AWS credentials, Docker with buildx, an ACM certificate (same region)
covering both `hostname` and `agents_hostname`, and a Route 53 zone or the ability to add CNAMEs.

## Steps

```bash
cd infra/terraform/envs/aws-dev
cp terraform.tfvars.example terraform.tfvars    # edit every placeholder
cp backend.tf.example backend.tf                # recommended: state holds secrets; uncomment and edit
terraform init
terraform apply -target=module.ecr
terraform output ecr_repositories
```

Build and push both images from the repository root with the `image_tag` from your tfvars. Tasks
run on ARM64.

```bash
aws ecr get-login-password --region <region> | docker login --username AWS --password-stdin <registry>
docker buildx build --platform linux/arm64 -f infra/docker/server.Dockerfile --target api -t <api repo>:<tag> --push .
docker buildx build --platform linux/arm64 -f infra/docker/web.Dockerfile -t <web repo>:<tag> --push apps/web
```

```bash
terraform -chdir=infra/terraform/envs/aws-dev apply
terraform -chdir=infra/terraform/envs/aws-dev output run_task
```

Run the migration as a one-off task with the values from `run_task`:

```bash
aws ecs run-task --cluster <cluster> --launch-type FARGATE --task-definition <task_definition> \
  --network-configuration 'awsvpcConfiguration={subnets=[<subnets>],securityGroups=[<security_groups>]}'
```

Create the first administrator with the same task and an override. The password is visible in the
task override record, so change it after the first sign-in.

```bash
--overrides '{"containerOverrides":[{"name":"migrate","command":["create-admin","--email","you@example.com"],"environment":[{"name":"BACKUPVAULT_ADMIN_PASSWORD","value":"<temporary>"}]}]}'
```

If DNS is not in Route 53, point both names at `load_balancer_dns_name`. Then follow the
[walkthrough](walkthrough.md). `agent_gateway_url` is where agents connect.

## After deploying

- Scrape `/metrics` with the `METRICS_TOKEN` (key of the `<name_prefix>/app` secret) as a bearer
  token. Both the dashboard and the agents hostname answer 401 without it, and the dashboard
  hostname additionally answers 404 unless `metrics_allowed_cidrs` allows the scraper.
- Email: set `ses_from_address` to a verified SES sender. Task egress is limited to HTTPS, the
  database and the cache, so plain SMTP on other ports will not leave the VPC.
- For the same reason, destinations used for **Download** from the control plane must be
  reachable over HTTPS (S3).
- Set `alarm_email` and confirm the subscription.
