param(
    [Parameter(Mandatory = $true)][string]$BucketName,
    [string]$Region = "ap-southeast-2",
    [string]$PythonExe = "C:\Users\User\.local\bin\python3.12.exe"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$SecretsFile = Join-Path $RepoRoot ".deploy-secrets.env"

function New-RandomPassword {
    $Chars = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789!@#$"
    $Bytes = New-Object byte[] 16
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($Bytes)
    return -join ($Bytes | ForEach-Object { $Chars[$_ % $Chars.Length] })
}

$EnvMap = @{}
if (Test-Path $SecretsFile) {
    foreach ($Line in Get-Content $SecretsFile) {
        if ($Line -match '^([A-Z0-9_]+)=(.+)$') { $EnvMap[$Matches[1]] = $Matches[2].Trim() }
    }
}

$Keys = @("SEED_ADMIN_PASSWORD", "SEED_TUTOR_PASSWORD", "SEED_STUDENT1_PASSWORD", "SEED_STUDENT2_PASSWORD")
$Added = $false
foreach ($K in $Keys) {
    if (-not $EnvMap.ContainsKey($K)) {
        $EnvMap[$K] = New-RandomPassword
        Add-Content -Path $SecretsFile -Value "$K=$($EnvMap[$K])"
        $Added = $true
    }
}
if ($Added) {
    Write-Host "Generated missing demo passwords in .deploy-secrets.env (gitignored; values not printed)."
}

$env:APP_ENV = "production"
$env:AWS_REGION = $Region
$env:S3_BUCKET_NAME = $BucketName
$env:SESSION_SECRET = if ($EnvMap.ContainsKey("SESSION_SECRET")) { $EnvMap["SESSION_SECRET"] } else { "seed-only-unused-secret" }
foreach ($K in $Keys) {
    Set-Item -Path "env:$K" -Value $EnvMap[$K]
}

Push-Location $RepoRoot
try {
    & $PythonExe -m app.seed
    if ($LASTEXITCODE -ne 0) { throw "Remote S3 seeding failed." }
} finally {
    Pop-Location
}
