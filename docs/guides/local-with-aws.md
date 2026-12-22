# Local stack against real AWS

Run the local containers with a real KMS key and S3 bucket, for example those of `aws-dev`. This
creates real AWS usage and cost. It runs in development mode with the demo databases: it is for
integration checks, not production.

```bash
cp deploy/compose/.env.aws.example deploy/compose/.env.aws
```

Fill in `AWS_REGION`, `OBJECTS_BUCKET` (`objects_bucket` output), `KMS_KEY_ID`
(`kms_key_alias` output) and optionally `AWS_PROFILE`, then:

```bash
make up-aws
```

Your `~/.aws` directory is mounted read-only into the API, gateway, worker and migrate
containers. Values sealed under Floci cannot be opened with real KMS, so run `make down` before
switching modes. `make down` stops the stack and deletes the local data; it does not remove AWS
resources (`terraform destroy` does).
