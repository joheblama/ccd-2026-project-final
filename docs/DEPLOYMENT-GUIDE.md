# Deployment Guide — AWS Elastic Beanstalk + CloudFront + Private S3

**Target Region:** `ap-southeast-2` (Sydney)  
**Target Stack:** Python 3.12 running on 64bit Amazon Linux 2023 (single instance)

## Prerequisites
- AWS CLI v2 authenticated (`aws sts get-caller-identity`).
- Budget alarm configured in AWS Billing before launching EC2/EB resources.
- **Note:** Never commit or screenshot `.deploy-secrets.env` or unredacted AWS account IDs.

## Steps
1. **Run automated deployment:**
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\deploy_aws.ps1 -Region ap-southeast-2
   ```
   *(If CloudFront stalls over 2 hours, pass `-SkipCloudFront` to run HTTP-only EB with fictional accounts and document the HTTPS trade-off.)*
2. **Seed the 4 fictional accounts + sample slots into private S3:**
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\seed_remote.ps1 -BucketName <your-private-bucket> -Region ap-southeast-2
   ```
   Passwords are generated into `.deploy-secrets.env` locally and never printed.
3. **Run smoke test:**
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\smoke_test.ps1 -BaseUrl https://<cloudfront-domain>
   ```
4. **Verify in AWS Console (redact Account ID before including screenshots in report):**
   - S3 bucket: Block Public Access ON, Versioning Enabled, AES-256 Encryption, `data/*.json` and `auth/credentials.json` present.
   - IAM role: least-privilege S3 policy scoped to `data/*` and `auth/*`.
   - Elastic Beanstalk: Environment Health `OK`.
   - CloudWatch Logs: `/health` and demo requests visible, zero tokens or passwords logged.
5. **Post-submission teardown (ONLY after submission is confirmed):**
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\teardown_aws.ps1 -ConfirmTeardown
   ```
