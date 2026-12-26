param(
    [Parameter(Mandatory = $true)][string]$BaseUrl
)

$ErrorActionPreference = "Stop"
$Base = $BaseUrl.TrimEnd("/")

Write-Host "=== Smoke testing $Base ==="
$Health = Invoke-RestMethod -Uri "$Base/health" -Method GET
Write-Host "GET /health -> status=$($Health.status), s3_reachable=$($Health.s3_reachable), time=$($Health.server_time_utc)"
if ($Health.status -ne "ok" -or -not $Health.s3_reachable) {
    throw "Health check did not report healthy S3-backed state."
}

$DocsResp = Invoke-WebRequest -Uri "$Base/api/docs" -Method GET -UseBasicParsing
Write-Host "GET /api/docs -> HTTP $($DocsResp.StatusCode)"

$LoginResp = Invoke-WebRequest -Uri "$Base/login" -Method GET -UseBasicParsing
Write-Host "GET /login -> HTTP $($LoginResp.StatusCode)"

Write-Host "Smoke test complete. Sign in with seeded credentials from .deploy-secrets.env to verify UI flows."
