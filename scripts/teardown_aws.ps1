param(
    [string]$Region = "ap-southeast-2",
    [string]$AppName = "officehours-tracker",
    [string]$EnvName = "officehours-tracker-prod",
    [string]$BucketName = "",
    [string]$RoleName = "officehours-eb-ec2-role",
    [string]$InstanceProfileName = "officehours-eb-ec2-profile",
    [string]$ServiceRoleName = "officehours-eb-service-role",
    [switch]$ConfirmTeardown,
    [switch]$DeleteBucket
)

$ErrorActionPreference = "Stop"
if (-not $ConfirmTeardown) {
    Write-Host "DRY-RUN ONLY. Run with -ConfirmTeardown ONLY after submission is confirmed."
    exit 0
}

Write-Host "=== Terminating Elastic Beanstalk environment ($EnvName) ==="
aws elasticbeanstalk terminate-environment --environment-name $EnvName --region $Region | Out-Null
aws elasticbeanstalk wait environment-terminated --environment-names $EnvName --region $Region

Write-Host "=== Deleting Elastic Beanstalk application ($AppName) ==="
aws elasticbeanstalk delete-application --application-name $AppName --terminate-env-by-force --region $Region | Out-Null

Write-Host "=== Note: Disable/delete any CloudFront distribution in the AWS Console if still active ==="
Write-Host "=== Cleaning IAM instance profile & roles ==="
aws iam remove-role-from-instance-profile --instance-profile-name $InstanceProfileName --role-name $RoleName 2>$null | Out-Null
aws iam delete-instance-profile --instance-profile-name $InstanceProfileName 2>$null | Out-Null
aws iam delete-role-policy --role-name $RoleName --policy-name "OfficeHoursS3LeastPrivilege" 2>$null | Out-Null
aws iam detach-role-policy --role-name $RoleName --policy-arn "arn:aws:iam::aws:policy/AWSElasticBeanstalkWebTier" 2>$null | Out-Null
aws iam delete-role --role-name $RoleName 2>$null | Out-Null

aws iam detach-role-policy --role-name $ServiceRoleName --policy-arn "arn:aws:iam::aws:policy/service-role/AWSElasticBeanstalkEnhancedHealth" 2>$null | Out-Null
aws iam detach-role-policy --role-name $ServiceRoleName --policy-arn "arn:aws:iam::aws:policy/AWSElasticBeanstalkManagedUpdatesCustomerRolePolicy" 2>$null | Out-Null
aws iam delete-role --role-name $ServiceRoleName 2>$null | Out-Null

if ($DeleteBucket -and $BucketName) {
    Write-Host "=== Emptying & deleting S3 bucket ($BucketName) requires manual version purge if versioned ==="
    aws s3 rm "s3://$BucketName" --recursive --region $Region | Out-Null
    Write-Host "Delete object versions via S3 console (Empty bucket) then delete $BucketName."
}
Write-Host "Teardown complete."
