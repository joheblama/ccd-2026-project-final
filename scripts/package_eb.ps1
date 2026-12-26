param(
    [string]$OutputZip = "eb-bundle.zip"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$OutPath = Join-Path $RepoRoot $OutputZip
if (Test-Path $OutPath) { Remove-Item $OutPath -Force }

$StageDir = Join-Path ([System.IO.Path]::GetTempPath()) ("eb-stage-" + [Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $StageDir | Out-Null

try {
    Copy-Item (Join-Path $RepoRoot "Procfile") $StageDir
    Copy-Item (Join-Path $RepoRoot "requirements.txt") $StageDir
    Copy-Item (Join-Path $RepoRoot ".ebextensions") (Join-Path $StageDir ".ebextensions") -Recurse
    Copy-Item (Join-Path $RepoRoot "app") (Join-Path $StageDir "app") -Recurse

    # Remove Python bytecode caches from staging copy
    Get-ChildItem -Path $StageDir -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force
    Get-ChildItem -Path $StageDir -Recurse -File -Filter "*.pyc" | Remove-Item -Force

    # Build POSIX-path zip so Linux Elastic Beanstalk unpacks cleanly
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $Zip = [System.IO.Compression.ZipFile]::Open($OutPath, "Create")
    try {
        $Files = Get-ChildItem -Path $StageDir -Recurse -File -Force
        foreach ($File in $Files) {
            $Rel = $File.FullName.Substring($StageDir.Length).TrimStart('\', '/') -replace '\\', '/'
            [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($Zip, $File.FullName, $Rel) | Out-Null
        }
    } finally {
        $Zip.Dispose()
    }
    Write-Host "Created clean Elastic Beanstalk bundle: $OutPath"
} finally {
    if (Test-Path $StageDir) { Remove-Item $StageDir -Recurse -Force }
}
