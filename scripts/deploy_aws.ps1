param(
    [string]$Region = "ap-southeast-2",
    [string]$AppName = "officehours-tracker",
    [string]$EnvName = "officehours-tracker-prod",
    [string]$BucketName = "",
    [string]$RoleName = "officehours-eb-ec2-role",
    [string]$InstanceProfileName = "officehours-eb-ec2-profile",
    [string]$ServiceRoleName = "officehours-eb-service-role",
    [string]$InstanceType = "t3.micro",
    [switch]$SkipCloudFront
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$SecretsFile = Join-Path $RepoRoot ".deploy-secrets.env"

function Assert-AwsOk($Msg) {
    if ($LASTEXITCODE -ne 0) { throw "AWS CLI command failed: $Msg" }
}

function Invoke-AwsProbe {
    param(
        [Parameter(Mandatory = $true)][string[]]$AwsArgs
    )
    $Prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        aws @AwsArgs 1>$null 2>$null
        return ($LASTEXITCODE -eq 0)
    } finally {
        $ErrorActionPreference = $Prev
    }
}

function Invoke-AwsText {
    param(
        [Parameter(Mandatory = $true)][string[]]$AwsArgs
    )
    $Prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $Out = aws @AwsArgs 2>$null
        if ($LASTEXITCODE -ne 0) {
            return $null
        }
        return ($Out | Out-String).Trim()
    } finally {
        $ErrorActionPreference = $Prev
    }
}

function Invoke-WithTempJsonFile {
    param(
        [Parameter(Mandatory = $true)][string]$Json,
        [Parameter(Mandatory = $true)][scriptblock]$ScriptBlock
    )
    $TempFile = [System.IO.Path]::GetTempFileName()
    try {
        # Write UTF-8 without BOM so PowerShell 5.1 never strips quotes or injects a BOM.
        [System.IO.File]::WriteAllText($TempFile, $Json, (New-Object System.Text.UTF8Encoding($false)))
        $FileUri = "file://$TempFile"
        & $ScriptBlock $FileUri
    } finally {
        Remove-Item $TempFile -Force -ErrorAction SilentlyContinue
    }
}

Write-Host "=== 1. Verifying AWS identity ==="
$IdentityJson = aws sts get-caller-identity --output json
Assert-AwsOk "sts get-caller-identity"
$Identity = $IdentityJson | ConvertFrom-Json
$AccountId = $Identity.Account
Write-Host "Verified IAM ARN: $($Identity.Arn) (Region: $Region)"

if (-not $BucketName) {
    $BucketName = "officehours-tracker-$AccountId-$Region"
}

# Load or generate SESSION_SECRET locally (never hardcoded or printed)
$SessionSecret = ""
if (Test-Path $SecretsFile) {
    foreach ($Line in Get-Content $SecretsFile) {
        if ($Line -match '^SESSION_SECRET=(.+)$') { $SessionSecret = $Matches[1].Trim() }
    }
}
if (-not $SessionSecret) {
    $Bytes = New-Object byte[] 32
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($Bytes)
    $SessionSecret = ([System.BitConverter]::ToString($Bytes) -replace '-', '').ToLowerInvariant()
    Add-Content -Path $SecretsFile -Value "SESSION_SECRET=$SessionSecret"
    Write-Host "Generated SESSION_SECRET in .deploy-secrets.env (gitignored)."
}

Write-Host "=== 2. Ensuring private S3 bucket ($BucketName) ==="
if (-not (Invoke-AwsProbe @("s3api", "head-bucket", "--bucket", $BucketName))) {
    aws s3api create-bucket --bucket $BucketName --region $Region --create-bucket-configuration "LocationConstraint=$Region" | Out-Null
    Assert-AwsOk "create-bucket"
}
aws s3api put-public-access-block --bucket $BucketName --public-access-block-configuration "BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true" | Out-Null
Assert-AwsOk "put-public-access-block"
aws s3api put-bucket-versioning --bucket $BucketName --versioning-configuration "Status=Enabled" | Out-Null
Assert-AwsOk "put-bucket-versioning"
$EncryptionConfig = '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
Invoke-WithTempJsonFile -Json $EncryptionConfig -ScriptBlock {
    param($FileUri)
    aws s3api put-bucket-encryption --bucket $BucketName --server-side-encryption-configuration $FileUri | Out-Null
    Assert-AwsOk "put-bucket-encryption"
}

Write-Host "=== 3. Ensuring IAM roles & least-privilege S3 policy ==="
$Ec2Trust = '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"ec2.amazonaws.com"},"Action":"sts:AssumeRole"}]}'
if (-not (Invoke-AwsProbe @("iam", "get-role", "--role-name", $RoleName))) {
    Invoke-WithTempJsonFile -Json $Ec2Trust -ScriptBlock {
        param($FileUri)
        aws iam create-role --role-name $RoleName --assume-role-policy-document $FileUri | Out-Null
        Assert-AwsOk "create-role ec2"
    }
}
aws iam attach-role-policy --role-name $RoleName --policy-arn "arn:aws:iam::aws:policy/AWSElasticBeanstalkWebTier" | Out-Null
Assert-AwsOk "attach AWSElasticBeanstalkWebTier"

$S3Policy = @"
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["s3:ListBucket", "s3:GetBucketLocation"],
      "Resource": "arn:aws:s3:::$BucketName"
    },
    {
      "Effect": "Allow",
      "Action": ["s3:GetObject", "s3:PutObject"],
      "Resource": [
        "arn:aws:s3:::$BucketName/data/*",
        "arn:aws:s3:::$BucketName/auth/*"
      ]
    }
  ]
}
"@
Invoke-WithTempJsonFile -Json $S3Policy -ScriptBlock {
    param($FileUri)
    aws iam put-role-policy --role-name $RoleName --policy-name "OfficeHoursS3LeastPrivilege" --policy-document $FileUri | Out-Null
    Assert-AwsOk "put-role-policy S3"
}

if (-not (Invoke-AwsProbe @("iam", "get-instance-profile", "--instance-profile-name", $InstanceProfileName))) {
    aws iam create-instance-profile --instance-profile-name $InstanceProfileName | Out-Null
    Assert-AwsOk "create-instance-profile"
    aws iam add-role-to-instance-profile --instance-profile-name $InstanceProfileName --role-name $RoleName | Out-Null
    Assert-AwsOk "add-role-to-instance-profile"
    Start-Sleep -Seconds 10
}

$EbTrust = '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"elasticbeanstalk.amazonaws.com"},"Action":"sts:AssumeRole"}]}'
if (-not (Invoke-AwsProbe @("iam", "get-role", "--role-name", $ServiceRoleName))) {
    Invoke-WithTempJsonFile -Json $EbTrust -ScriptBlock {
        param($FileUri)
        aws iam create-role --role-name $ServiceRoleName --assume-role-policy-document $FileUri | Out-Null
        Assert-AwsOk "create-role eb-service"
    }
    aws iam attach-role-policy --role-name $ServiceRoleName --policy-arn "arn:aws:iam::aws:policy/service-role/AWSElasticBeanstalkEnhancedHealth" | Out-Null
    aws iam attach-role-policy --role-name $ServiceRoleName --policy-arn "arn:aws:iam::aws:policy/AWSElasticBeanstalkManagedUpdatesCustomerRolePolicy" | Out-Null
}

Write-Host "=== 4. Packaging and uploading Elastic Beanstalk bundle ==="
& (Join-Path $PSScriptRoot "package_eb.ps1") -OutputZip "eb-bundle.zip"
$VersionLabel = "v-" + (Get-Date -Format "yyyyMMdd-HHmmss")
$BundleKey = "deploy/$VersionLabel.zip"
aws s3 cp (Join-Path $RepoRoot "eb-bundle.zip") "s3://$BucketName/$BundleKey" --region $Region --sse AES256 | Out-Null
Assert-AwsOk "upload eb bundle"

Write-Host "=== 5. Ensuring Elastic Beanstalk application & version ==="
$AppProbeOk = Invoke-AwsProbe @("elasticbeanstalk", "describe-applications", "--application-names", $AppName, "--region", $Region)
$AppExists = if ($AppProbeOk) {
    Invoke-AwsText @("elasticbeanstalk", "describe-applications", "--application-names", $AppName, "--region", $Region, "--query", "Applications[0].ApplicationName", "--output", "text")
} else {
    $null
}
if (-not $AppExists -or $AppExists -eq "None") {
    aws elasticbeanstalk create-application --application-name $AppName --description "COMP637 OfficeHours & LabSlot Tracker" --region $Region | Out-Null
    Assert-AwsOk "create-application"
}
aws elasticbeanstalk create-application-version --application-name $AppName --version-label $VersionLabel --source-bundle "S3Bucket=$BucketName,S3Key=$BundleKey" --region $Region | Out-Null
Assert-AwsOk "create-application-version"

$SolutionStack = aws elasticbeanstalk list-available-solution-stacks --region $Region --query "SolutionStacks[?contains(@, 'Amazon Linux 2023') && contains(@, 'running Python 3.12')] | [0]" --output text
if (-not $SolutionStack -or $SolutionStack -eq "None") {
    throw "Could not locate Python 3.12 AL2023 solution stack in $Region."
}
Write-Host "Using solution stack: $SolutionStack"

$CookieSecure = if ($SkipCloudFront) { "false" } else { "true" }
$OptionSettings = @(
    @{ Namespace = "aws:elasticbeanstalk:environment"; OptionName = "EnvironmentType"; Value = "SingleInstance" },
    @{ Namespace = "aws:elasticbeanstalk:environment"; OptionName = "ServiceRole"; Value = $ServiceRoleName },
    @{ Namespace = "aws:autoscaling:launchconfiguration"; OptionName = "IamInstanceProfile"; Value = $InstanceProfileName },
    @{ Namespace = "aws:autoscaling:launchconfiguration"; OptionName = "InstanceType"; Value = $InstanceType },
    @{ Namespace = "aws:elasticbeanstalk:application:environment"; OptionName = "APP_ENV"; Value = "production" },
    @{ Namespace = "aws:elasticbeanstalk:application:environment"; OptionName = "AWS_REGION"; Value = $Region },
    @{ Namespace = "aws:elasticbeanstalk:application:environment"; OptionName = "S3_BUCKET_NAME"; Value = $BucketName },
    @{ Namespace = "aws:elasticbeanstalk:application:environment"; OptionName = "SESSION_SECRET"; Value = $SessionSecret },
    @{ Namespace = "aws:elasticbeanstalk:application:environment"; OptionName = "COOKIE_SECURE"; Value = $CookieSecure }
)
$OptionSettingsJson = ConvertTo-Json -InputObject $OptionSettings -Depth 5
Invoke-WithTempJsonFile -Json $OptionSettingsJson -ScriptBlock {
    param($FileUri)
    $EnvProbeOk = Invoke-AwsProbe @("elasticbeanstalk", "describe-environments", "--application-name", $AppName, "--environment-names", $EnvName, "--no-include-deleted", "--region", $Region)
    $EnvStatus = if ($EnvProbeOk) {
        Invoke-AwsText @("elasticbeanstalk", "describe-environments", "--application-name", $AppName, "--environment-names", $EnvName, "--no-include-deleted", "--region", $Region, "--query", "Environments[0].Status", "--output", "text")
    } else {
        $null
    }
    if (-not $EnvStatus -or $EnvStatus -eq "None") {
        Write-Host "Creating single-instance EB environment $EnvName..."
        aws elasticbeanstalk create-environment --application-name $AppName --environment-name $EnvName --solution-stack-name $SolutionStack --version-label $VersionLabel --option-settings $FileUri --region $Region | Out-Null
        Assert-AwsOk "create-environment"
    } else {
        Write-Host "Updating existing EB environment $EnvName to $VersionLabel..."
        aws elasticbeanstalk update-environment --environment-name $EnvName --version-label $VersionLabel --option-settings $FileUri --region $Region | Out-Null
        Assert-AwsOk "update-environment"
    }
}

Write-Host "Waiting for EB environment to become ready..."
aws elasticbeanstalk wait environment-updated --environment-names $EnvName --region $Region
$EbCname = aws elasticbeanstalk describe-environments --environment-names $EnvName --region $Region --query "Environments[0].CNAME" --output text
Write-Host "EB HTTP Origin: http://$EbCname"

$CloudFrontDomain = ""
if (-not $SkipCloudFront) {
    Write-Host "=== 6. Ensuring CloudFront HTTPS distribution ==="
    $CfProbeOk = Invoke-AwsProbe @("cloudfront", "list-distributions")
    $ExistingCf = if ($CfProbeOk) {
        Invoke-AwsText @("cloudfront", "list-distributions", "--query", "DistributionList.Items[?Origins.Items[0].DomainName=='$EbCname'].DomainName | [0]", "--output", "text")
    } else {
        $null
    }
    if (-not $ExistingCf -or $ExistingCf -eq "None") {
        $CallerRef = "officehours-" + (Get-Date -Format "yyyyMMddHHmmss")
        $CfConfig = @"
{
  "CallerReference": "$CallerRef",
  "Comment": "COMP637 OfficeHours & LabSlot Tracker HTTPS",
  "Enabled": true,
  "Origins": {
    "Quantity": 1,
    "Items": [
      {
        "Id": "eb-origin",
        "DomainName": "$EbCname",
        "CustomOriginConfig": {
          "HTTPPort": 80,
          "HTTPSPort": 443,
          "OriginProtocolPolicy": "http-only"
        }
      }
    ]
  },
  "DefaultCacheBehavior": {
    "TargetOriginId": "eb-origin",
    "ViewerProtocolPolicy": "redirect-to-https",
    "AllowedMethods": {
      "Quantity": 7,
      "Items": ["GET","HEAD","OPTIONS","PUT","POST","PATCH","DELETE"],
      "CachedMethods": { "Quantity": 2, "Items": ["GET","HEAD"] }
    },
    "CachePolicyId": "4135ea2d-6df8-44a3-9df3-4b5a84be39ad",
    "OriginRequestPolicyId": "216adef6-5c7f-47e4-b989-5492eafa07d3"
  }
}
"@
        $CloudFrontDomain = Invoke-WithTempJsonFile -Json $CfConfig -ScriptBlock {
            param($FileUri)
            $Domain = aws cloudfront create-distribution --distribution-config $FileUri --query "Distribution.DomainName" --output text
            Assert-AwsOk "create-distribution"
            return $Domain
        }
    } else {
        $CloudFrontDomain = $ExistingCf
    }
    Write-Host "CloudFront HTTPS URL: https://$CloudFrontDomain (note: edge deployment can take 5-15 min)"
}

Write-Host ""
Write-Host "=== Deploy summary ==="
Write-Host "S3 Bucket   : $BucketName (private, versioned, AES-256)"
Write-Host "EB Env      : $EnvName ($Region)"
Write-Host "EB Origin   : http://$EbCname"
if ($CloudFrontDomain) { Write-Host "HTTPS URL   : https://$CloudFrontDomain" }
Write-Host "Secrets file: .deploy-secrets.env (do NOT commit or screenshot)"
