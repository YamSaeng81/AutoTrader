<#
.SYNOPSIS
    FD16 운영 PostgreSQL 백업 무결성 읽기 전용 검증 스크립트.

.DESCRIPTION
    단일 읽기 전용 SSH 접속(포트 1822, base64 원격 스크립트 전송)으로 운영 서버의
    PostgreSQL 백업 디렉터리 상태를 점검한다.
    db-backup 컨테이너(scripts/db-backup/backup-loop.sh)가 생성하는 평문 SQL gzip 덤프
    (backup_YYYYMMDD_HHMMSS.sql.gz) 규약을 기준으로 다음 불변 조건을 검증한다:
      1. .last_success 존재 여부 및 최종 성공 경과 시간(< MaxAgeHours, 기본 26시간)
      2. 최신 backup_*.sql.gz 파일 존재 여부 및 최소 용량(>= MinBytes, 기본 1 MiB)
      3. gzip -t 압축 무결성 검사 및 SHA-256 해시 출력
      4. 압축 해제 말미에 "PostgreSQL database dump complete" 종료 마커 존재 여부
      5. 보존 백업 파일 개수 및 백업 디스크 여유 공간(df -h)
    운영 DB·컨테이너·파일을 일절 변경하지 않으며, 서버 밖 격리 복원 드릴
    (scripts/db-restore-drill.sh <backup.sql.gz> <SHA-256> <이미지> <TimescaleDB 버전>)
    실행 명령을 함께 안내한다.

.EXAMPLE
    .\scripts\ops\verify_backup_integrity.ps1
    .\scripts\ops\verify_backup_integrity.ps1 -SshHost "yhpapa.iptime.org" -SshPort 1822 -SshUser "manicstr"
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
    [int]$MaxAgeHours = 26,

    [Parameter(Mandatory = $false)]
    [long]$MinBytes = 1048576,

    [Parameter(Mandatory = $false)]
    [int]$MinRetentionCount = 1,

    [Parameter(Mandatory = $false)]
    [int]$MaxDiskUsagePct = 90,

    [Parameter(Mandatory = $false)]
    [string]$ReportPath = ""
)

$ErrorActionPreference = "Stop"

if ($SshHost -notmatch '^[a-zA-Z0-9._-]+$') {
    Write-Host "[ERROR] 유효하지 않은 SshHost 형식입니다: $SshHost" -ForegroundColor Red
    exit 2
}
if ($SshUser -notmatch '^[a-zA-Z0-9._-]+$') {
    Write-Host "[ERROR] 유효하지 않은 SshUser 형식입니다: $SshUser" -ForegroundColor Red
    exit 2
}
if ($SshPort -lt 1 -or $SshPort -gt 65535) {
    Write-Host "[ERROR] 유효하지 않은 SshPort 값입니다: $SshPort" -ForegroundColor Red
    exit 2
}
if ($RemoteBackupSubdir -notmatch '^[a-zA-Z0-9_./-]+$' -or $RemoteBackupSubdir.Contains('..')) {
    Write-Host "[ERROR] 유효하지 않은 RemoteBackupSubdir 경로입니다(영숫자/._/- 만 허용, .. 금지): $RemoteBackupSubdir" -ForegroundColor Red
    exit 2
}
if ($MaxAgeHours -le 0 -or $MinBytes -le 0 -or $MinRetentionCount -lt 1 -or $MaxDiskUsagePct -lt 10 -or $MaxDiskUsagePct -gt 99) {
    Write-Host "[ERROR] MaxAgeHours/MinBytes/MinRetentionCount는 양수, MaxDiskUsagePct는 10~99 범위여야 합니다." -ForegroundColor Red
    exit 2
}

$targetAddr = "${SshUser}@${SshHost}"
$remoteDisplayDir = if ($RemoteBackupSubdir.StartsWith("/")) { $RemoteBackupSubdir } else { "`$HOME/$RemoteBackupSubdir" }

Write-Host "=== FD16 PostgreSQL 백업 무결성 읽기 전용 검증 ===" -ForegroundColor Cyan
Write-Host "대상 호스트  : $targetAddr (port $SshPort)"
Write-Host "원격 백업경로: $remoteDisplayDir"
Write-Host "허용 경과시간: ${MaxAgeHours}h 미만 / 최소 크기: $MinBytes bytes / 최소 보존: ${MinRetentionCount}개"
Write-Host "※ OpenSSH가 비밀번호를 직접 요청할 수 있습니다 (비밀번호는 저장되지 않습니다)." -ForegroundColor Yellow
Write-Host ""

$remoteScript = @'
set -eu
RAW_SUBDIR="__REMOTE_SUBDIR__"
case "$RAW_SUBDIR" in
    /*) BACKUP_DIR="$RAW_SUBDIR" ;;
    *)  BACKUP_DIR="$HOME/$RAW_SUBDIR" ;;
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
COUNT=$(ls -1 "$BACKUP_DIR"/backup_*.sql.gz 2>/dev/null | wc -l | tr -d ' ')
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

if ! gunzip -c "$LATEST" | tail -n 10 | grep -q "PostgreSQL database dump complete"; then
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
echo "[PASS] BACKUP_INTEGRITY_ALL_CHECKS_OK"
'@

$remoteScript = $remoteScript.Replace("__REMOTE_SUBDIR__", $RemoteBackupSubdir)
$remoteScript = $remoteScript.Replace("__MAX_AGE_HOURS__", "$MaxAgeHours")
$remoteScript = $remoteScript.Replace("__MIN_BYTES__", "$MinBytes")
$remoteScript = $remoteScript.Replace("__MIN_COUNT__", "$MinRetentionCount")
$remoteScript = $remoteScript.Replace("__MAX_DISK_PCT__", "$MaxDiskUsagePct")
$remoteScriptUnix = ($remoteScript -replace "`r`n", "`n")
if (-not $remoteScriptUnix.EndsWith("`n")) { $remoteScriptUnix += "`n" }
$b64 = [Convert]::ToBase64String([System.Text.UTF8Encoding]::new($false).GetBytes($remoteScriptUnix))
$remoteCmd = "tr -d '\r\n' | base64 -d | sh -s"

# PowerShell 5.1 에서 ssh 배너/경고 stderr 가 ErrorActionPreference=Stop 으로 스크립트를 중단하지 않도록 격리 실행
$prevPref = $ErrorActionPreference
$ErrorActionPreference = "Continue"
try {
    $outputLines = $b64 | & ssh -p $SshPort -o ConnectTimeout=15 $targetAddr $remoteCmd 2>&1
    $sshExit = $LASTEXITCODE
} finally {
    $ErrorActionPreference = $prevPref
}

foreach ($line in $outputLines) {
    Write-Host "$line"
}

if (-not [string]::IsNullOrWhiteSpace($ReportPath)) {
    $reportPayload = [ordered]@{
        checkedAtKst       = (Get-Date).ToString("yyyy-MM-ddTHH:mm:ssK")
        sshTarget          = $targetAddr
        sshPort            = $SshPort
        remoteBackupSubdir = $RemoteBackupSubdir
        maxAgeHours        = $MaxAgeHours
        minBytes           = $MinBytes
        minRetentionCount  = $MinRetentionCount
        exitCode           = $sshExit
        passed             = ($sshExit -eq 0)
        output             = @($outputLines | ForEach-Object { "$_" })
    }
    $reportDir = Split-Path -Parent $ReportPath
    if (-not [string]::IsNullOrWhiteSpace($reportDir) -and -not (Test-Path $reportDir)) {
        New-Item -ItemType Directory -Path $reportDir -Force | Out-Null
    }
    [System.IO.File]::WriteAllText($ReportPath, ($reportPayload | ConvertTo-Json -Depth 5), [System.Text.UTF8Encoding]::new($false))
    Write-Host "[INFO] 검증 리포트 저장 완료: $ReportPath" -ForegroundColor Gray
}

Write-Host ""
Write-Host "[참고] 서버 밖 PC 격리 복원 드릴(--network none 임시 컨테이너, 필수 4인자):" -ForegroundColor DarkCyan
Write-Host "  bash scripts/db-restore-drill.sh <로컬사본.sql.gz> <위 latest_sha256> <운영 DB 이미지> <기대 TimescaleDB 버전>" -ForegroundColor Gray
Write-Host "  예) bash scripts/db-restore-drill.sh /path/to/backup_YYYYMMDD_HHMMSS.sql.gz <sha256> timescale/timescaledb:2.17.2-pg15 2.17.2" -ForegroundColor Gray

if ($sshExit -ne 0) {
    Write-Host "[FAIL] 백업 무결성 검증 실패 (exit=$sshExit)" -ForegroundColor Red
    exit $sshExit
}

Write-Host "[PASS] FD16 백업 무결성 검증 완료" -ForegroundColor Green
exit 0
