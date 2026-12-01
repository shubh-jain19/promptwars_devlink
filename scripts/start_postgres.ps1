$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$PgBin = Join-Path $Root ".postgres\pgsql\bin"
$PgData = Join-Path $Root ".postgres\data"
$PgLog = Join-Path $Root ".postgres\postgres.log"
$PwFile = Join-Path $Root ".postgres\pgpass.txt"

if (-not (Test-Path $PgBin)) {
    throw "PostgreSQL binaries not found at $PgBin"
}

if (-not (Test-Path (Join-Path $PgData "PG_VERSION"))) {
    New-Item -ItemType Directory -Force -Path $PgData | Out-Null
    Set-Content -Path $PwFile -Value "postgres" -NoNewline
    & (Join-Path $PgBin "initdb.exe") -D $PgData -U postgres --auth=trust --encoding=UTF8 --locale=C | Out-Host
}

& (Join-Path $PgBin "pg_ctl.exe") -D $PgData -l $PgLog -o "-p 5432 -h 127.0.0.1" start | Out-Host
Start-Sleep -Seconds 2

# Ensure database exists
$env:PGPASSWORD = "postgres"
$exists = & (Join-Path $PgBin "psql.exe") -h 127.0.0.1 -p 5432 -U postgres -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='grievance_ai'"
if ($exists.Trim() -ne "1") {
    & (Join-Path $PgBin "createdb.exe") -h 127.0.0.1 -p 5432 -U postgres grievance_ai | Out-Host
    Write-Host "Created database grievance_ai"
} else {
    Write-Host "Database grievance_ai already exists"
}
