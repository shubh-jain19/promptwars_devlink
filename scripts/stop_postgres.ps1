$Root = Split-Path -Parent $PSScriptRoot
$PgBin = Join-Path $Root ".postgres\pgsql\bin"
$PgData = Join-Path $Root ".postgres\data"
if (Test-Path (Join-Path $PgData "postmaster.pid")) {
    & (Join-Path $PgBin "pg_ctl.exe") -D $PgData stop | Out-Host
}
