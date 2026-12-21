<#
.SYNOPSIS
    FD16 운영 PostgreSQL 백업 무결성 및 복구 기준 메타 읽기 전용 검증 스크립트 (FD08 실행 경계 연동).

.DESCRIPTION
    단일 읽기 전용 SSH 접속(FD08 Invoke-OpsRemoteBashReadOnly 경유, 기본 포트 1822)으로
    운영 서버의 PostgreSQL 백업 디렉터리 상태와 격리 복구 훈련 기준 메타(DB 이미지·TimescaleDB·Flyway 버전)를
    점검한다. 운영 DB·컨테이너·파일을 일절 변경하지 않으며, 테스트 모드에서는 운영 대상을 차단한다.
      1. .last_success 존재 여부 및 최종 성공 경과 시간(< MaxAgeHours, 기본 26시간)
      2. 최신 backup_*.sql.gz 파일 존재 여부 및 최소 용량(>= MinBytes, 기본 1 MiB)
      3. gzip -t 압축 무결성 검사 및 SHA-256 해시 출력
      4. 압축 해제 말미에 "PostgreSQL database dump complete" 종료 마커 존재 여부
      5. 보존 백업 파일 개수 및 백업 디스크 여유 공간(df -h)
      6. 운영 DB 컨테이너 이미지 다이제스트, TimescaleDB/PostgreSQL 버전, Flyway 최신 성공 버전(READ ONLY)

.EXAMPLE
    .\scripts\ops\verify_backup_integrity.ps1
    .\scripts\ops\verify_backup_integrity.ps1 -DryRun
    .\scripts\ops\verify_backup_integrity.ps1 -ReportPath docs\evidence\fd16-restore-drill-20261221\backup-integrity.json
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $false)]
    [string]$SshHost = $(if ($env:PROD_SSH_HOST) { $env:PROD_SSH_HOST } else { "yhpapa.iptime.org" }),

    [Parameter(Mandatory = $false)]
    [int]$SshPort = $(if ($env:PROD_SSH_PORT) { [int]$env:PROD_SSH_PORT } else { 1822 }),

    [Parameter(Mandatory = $false)]
    [string]$SshUser = $(if ($env:PROD_SSH_USER) { $env:PROD_SSH_USER } else { "manicstr" }),

    [Parameter(Mandatory = $false)]
    [string]$RemoteBackupSubdir = "crypto_trader/AutoTrader/backups",

    [Parameter(Mandatory = $false)]
    [string]$RemoteComposeSubdir = "crypto_trader/AutoTrader",

    [Parameter(Mandatory = $false)]
    [int]$MaxAgeHours = 26,

    [Parameter(Mandatory = $false)]
    [long]$MinBytes = 1048576,

    [Parameter(Mandatory = $false)]
    [int]$MinRetentionCount = 1,

    [Parameter(Mandatory = $false)]
    [int]$MaxDiskUsagePct = 90,

    [Parameter(Mandatory = $false)]
    [string]$ReportPath = "",

    [Parameter(Mandatory = $false)]
    [switch]$DryRun,

    [Parameter(Mandatory = $false)]
    [switch]$TestMode
)

$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "lib/ops_exec_guard.ps1")
Initialize-OpsUtf8Console

Assert-OpsTargetSafe -SshHost $SshHost -SshUser $SshUser -SshPort $SshPort -TestMode:$TestMode

if ($RemoteBackupSubdir -notmatch '^[a-zA-Z0-9_./-]+$' -or $RemoteBackupSubdir.Contains('..')) {
    throw "유효하지 않은 RemoteBackupSubdir 경로입니다(영숫자/._/- 만 허용, .. 금지): $RemoteBackupSubdir"
}
if ($RemoteComposeSubdir -notmatch '^[a-zA-Z0-9_./-]+$' -or $RemoteComposeSubdir.Contains('..')) {
    throw "유효하지 않은 RemoteComposeSubdir 경로입니다(영숫자/._/- 만 허용, .. 금지): $RemoteComposeSubdir"
}
if ($MaxAgeHours -le 0 -or $MinBytes -le 0 -or $MinRetentionCount -lt 1 -or $MaxDiskUsagePct -lt 10 -or $MaxDiskUsagePct -gt 99) {
    throw "MaxAgeHours/MinBytes/MinRetentionCount는 양수, MaxDiskUsagePct는 10~99 범위여야 합니다."
}

$targetAddr = "${SshUser}@${SshHost}"
$remoteDisplayDir = if ($RemoteBackupSubdir.StartsWith("/")) { $RemoteBackupSubdir } else { "`$HOME/$RemoteBackupSubdir" }

Write-Host "=== FD16 PostgreSQL 백업 무결성 및 복구 메타 읽기 전용 검증 ===" -ForegroundColor Cyan
Write-Host "대상 호스트  : $targetAddr (port $SshPort)"
Write-Host "원격 백업경로: $remoteDisplayDir"
Write-Host "허용 경과시간: ${MaxAgeHours}h 미만 / 최소 크기: $MinBytes bytes / 최소 보존: ${MinRetentionCount}개"
if ($DryRun) {
    Write-Host "실행 모드    : DryRun (원격 SSH 접속 없음)" -ForegroundColor Yellow
} else {
    Write-Host "※ OpenSSH가 비밀번호를 직접 요청할 수 있습니다 (비밀번호는 저장되지 않습니다)." -ForegroundColor Yellow
}
Write-Host ""

$remoteScript = @'
set -euo pipefail
RAW_SUBDIR="__REMOTE_SUBDIR__"
case "$RAW_SUBDIR" in
    /*) BACKUP_DIR="$RAW_SUBDIR" ;;
    *)  BACKUP_DIR="$HOME/$RAW_SUBDIR" ;;
esac
RAW_COMPOSE="__REMOTE_COMPOSE__"
case "$RAW_COMPOSE" in
    /*) COMPOSE_DIR="$RAW_COMPOSE" ;;
    *)  COMPOSE_DIR="$HOME/$RAW_COMPOSE" ;;
esac
MAX_AGE_HOURS=__MAX_AGE_HOURS__
MIN_BYTES=__MIN_BYTES__
MIN_COUNT=__MIN_COUNT__
MAX_DISK_PCT=__MAX_DISK_PCT__

echo "[INFO] host=$(hostname) utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "[INFO] backup_dir=$BACKUP_DIR"
if [ ! -d "$BACKUP_DIR" ]; then
    echo "[FAIL] BACKUP_DIR_MISSING=$BACKUP_DIR"
    exit 10
fi

MARKER="$BACKUP_DIR/.last_success"
if [ ! -f "$MARKER" ]; then
    echo "[FAIL] LAST_SUCCESS_MARKER_MISSING=$MARKER"
    exit 11
fi

NOW_EPOCH=$(date +%s)
MARKER_EPOCH=$(stat -c %Y "$MARKER" 2>/dev/null || date -r "$MARKER" +%s)
AGE_SEC=$((NOW_EPOCH - MARKER_EPOCH))
MAX_AGE_SEC=$((MAX_AGE_HOURS * 3600))
echo "[INFO] last_success_age_sec=$AGE_SEC max_age_sec=$MAX_AGE_SEC marker_text=$(tr '\n' ' ' < "$MARKER")"
if [ "$AGE_SEC" -gt "$MAX_AGE_SEC" ]; then
    echo "[FAIL] BACKUP_TOO_OLD age_sec=$AGE_SEC"
    exit 12
fi

LATEST=$(ls -1t "$BACKUP_DIR"/backup_*.sql.gz 2>/dev/null | head -n 1 || true)
COUNT=$(find "$BACKUP_DIR" -maxdepth 1 -type f -name 'backup_*.sql.gz' | wc -l | tr -d ' ')
echo "[INFO] backup_count=$COUNT latest=$LATEST"
if [ -z "$LATEST" ] || [ ! -f "$LATEST" ]; then
    echo "[FAIL] NO_BACKUP_FILES"
    exit 13
fi
if [ "$COUNT" -lt "$MIN_COUNT" ]; then
    echo "[FAIL] RETENTION_COUNT_LOW count=$COUNT min=$MIN_COUNT"
    exit 14
fi

SIZE=$(wc -c < "$LATEST" | tr -d ' ')
echo "[INFO] latest_size_bytes=$SIZE min_bytes=$MIN_BYTES"
if [ "$SIZE" -lt "$MIN_BYTES" ]; then
    echo "[FAIL] BACKUP_SIZE_TOO_SMALL size=$SIZE"
    exit 15
fi

SHA=$(sha256sum "$LATEST" | cut -d' ' -f1)
echo "[INFO] latest_sha256=$SHA"

if ! gzip -t "$LATEST"; then
    echo "[FAIL] GZIP_CORRUPTED file=$LATEST"
    exit 16
fi
echo "[PASS] gzip_integrity=OK"

TAIL_LINES=$(gunzip -c "$LATEST" | tail -n 10)
if ! printf '%s\n' "$TAIL_LINES" | grep -q "PostgreSQL database dump complete"; then
    echo "[FAIL] DUMP_END_MARKER_MISSING file=$LATEST"
    exit 17
fi
echo "[PASS] sql_dump_end_marker=OK"

echo "[INFO] disk_usage:"
df -h "$BACKUP_DIR"
DISK_PCT=$(df -P "$BACKUP_DIR" | awk 'NR==2 {gsub(/%/, "", $5); print $5}')
echo "[INFO] disk_used_pct=${DISK_PCT}% max_disk_pct=${MAX_DISK_PCT}%"
if [ -n "$DISK_PCT" ] && [ "$DISK_PCT" -gt "$MAX_DISK_PCT" ]; then
    echo "[FAIL] DISK_USAGE_HIGH used_pct=${DISK_PCT}% max=${MAX_DISK_PCT}%"
    exit 18
fi

# 격리 복구 훈련 인자 확보용 운영 DB 메타(읽기 전용, 실패해도 백업 무결성 판정과 구분 표기)
if [ -f "$COMPOSE_DIR/docker-compose.prod.yml" ]; then
    DB_CID=$(cd "$COMPOSE_DIR" && docker compose -f docker-compose.prod.yml ps -q db 2>/dev/null || true)
    if [ -n "$DB_CID" ]; then
        DB_IMAGE=$(docker inspect --format '{{.Config.Image}}' "$DB_CID" 2>/dev/null || true)
        DB_IMG_ID=$(docker inspect --format '{{.Image}}' "$DB_CID" 2>/dev/null || true)
        DB_DIGEST=""
        if [ -n "$DB_IMG_ID" ]; then
            DB_DIGEST=$(docker image inspect --format '{{range .RepoDigests}}{{.}}{{"\n"}}{{end}}' "$DB_IMG_ID" 2>/dev/null | head -n 1 || true)
        fi
        echo "[META] db_image=${DB_IMAGE:-unknown}"
        echo "[META] db_image_digest=${DB_DIGEST:-unknown}"
        DB_META=$(cd "$COMPOSE_DIR" && docker compose -f docker-compose.prod.yml exec -T db \
            psql -X -q -A -t -v ON_ERROR_STOP=1 -U trader -d crypto_auto_trader <<'SQL' 2>/dev/null || true
BEGIN TRANSACTION READ ONLY;
SELECT 'timescaledb_version=' || coalesce((SELECT extversion FROM pg_extension WHERE extname='timescaledb'), 'unknown')
    || '|pg_version=' || current_setting('server_version')
    || '|flyway_latest=' || coalesce((SELECT version FROM flyway_schema_history WHERE success AND version IS NOT NULL ORDER BY installed_rank DESC LIMIT 1), 'missing')
    || '|flyway_failed=' || (SELECT count(*) FROM flyway_schema_history WHERE NOT success);
ROLLBACK;
SQL
        )
        if [ -n "$DB_META" ]; then
            echo "[META] $(echo "$DB_META" | tr -d '\r' | grep '^timescaledb_version=' | head -n 1)"
        else
            echo "[META] db_query=unavailable"
        fi
    else
        echo "[META] db_container=not_running"
    fi
else
    echo "[META] compose_file=missing"
fi

echo "[PASS] BACKUP_INTEGRITY_ALL_CHECKS_OK"
'@

$remoteScript = $remoteScript.Replace("__REMOTE_SUBDIR__", $RemoteBackupSubdir)
$remoteScript = $remoteScript.Replace("__REMOTE_COMPOSE__", $RemoteComposeSubdir)
$remoteScript = $remoteScript.Replace("__MAX_AGE_HOURS__", "$MaxAgeHours")
$remoteScript = $remoteScript.Replace("__MIN_BYTES__", "$MinBytes")
$remoteScript = $remoteScript.Replace("__MIN_COUNT__", "$MinRetentionCount")
$remoteScript = $remoteScript.Replace("__MAX_DISK_PCT__", "$MaxDiskUsagePct")

$res = Invoke-OpsRemoteBashReadOnly -ScriptText $remoteScript -SshHost $SshHost -SshUser $SshUser -SshPort $SshPort -DryRun:$DryRun -TestMode:$TestMode

if (-not $DryRun -and -not [string]::IsNullOrEmpty($res.Output)) {
    Write-Host $res.Output
}

$outputLines = if ([string]::IsNullOrEmpty($res.Output)) { @() } else { @($res.Output -split "`r?`n") }
if (-not [string]::IsNullOrWhiteSpace($ReportPath)) {
    $reportPayload = [ordered]@{
        checkedAtKst        = $res.ExecutedAtKst
        sshTarget           = $targetAddr
        sshPort             = $SshPort
        remoteBackupSubdir  = $RemoteBackupSubdir
        remoteComposeSubdir = $RemoteComposeSubdir
        maxAgeHours         = $MaxAgeHours
        minBytes            = $MinBytes
        minRetentionCount   = $MinRetentionCount
        dryRun              = [bool]$DryRun
        exitCode            = $res.ExitCode
        passed              = ($res.ExitCode -eq 0)
        remoteCommand       = $res.RemoteCommand
        scriptText          = $(if ($DryRun) { $res.ScriptText } else { $null })
        output              = $outputLines
    }
    $saved = Save-OpsReportUtf8 -Path $ReportPath -Text ($reportPayload | ConvertTo-Json -Depth 5)
    Write-Host "[INFO] 검증 리포트 저장 완료: $saved" -ForegroundColor Gray
}

Write-Host ""
Write-Host "[참고] 서버 밖 PC 격리 복원 드릴(--network none 임시 컨테이너, 성과 미조회):" -ForegroundColor DarkCyan
Write-Host "  (V103 확장 PowerShell) .\scripts\ops\run_isolated_restore_drill.ps1 -BackupFile <사본.sql.gz> -ExpectedSha256 <latest_sha256> -Image <db_image_digest> -ExpectedTimescaleVersion <timescaledb_version>" -ForegroundColor Gray
Write-Host "  (기존 Bash 기준선)     bash scripts/db-restore-drill.sh <사본.sql.gz> <latest_sha256> <db_image_digest> <timescaledb_version>" -ForegroundColor Gray

if ($res.ExitCode -ne 0) {
    Write-Host "[FAIL] 백업 무결성 검증 실패 (exit=$($res.ExitCode))" -ForegroundColor Red
    exit $res.ExitCode
}

if ($DryRun) {
    Write-Host "[PASS] FD16 백업 무결성 검증 DryRun 완료 (SSH 호출 0회)" -ForegroundColor Green
} else {
    Write-Host "[PASS] FD16 백업 무결성 검증 완료" -ForegroundColor Green
}
exit 0
