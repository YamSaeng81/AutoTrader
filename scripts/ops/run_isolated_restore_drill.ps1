<#
.SYNOPSIS
    FD16 3차 — V104(V103 하위 호환) 격리 PostgreSQL/TimescaleDB 백업 복원 훈련 스크립트 (운영 접속 0회, 성과 미조회).

.DESCRIPTION
    운영 서버 밖 PC에 보관한 평문 SQL gzip 백업 사본 1개를 포트 비노출(--network none) 임시
    TimescaleDB 컨테이너에 복원하여 다음 5단계를 자동 검증한다:
      1. 파일 SHA-256 해시 일치 · .NET GZipStream 압축 무결성 · 말미 "PostgreSQL database dump complete" 마커
      2. --network none 포트 비노출 일회용 컨테이너 기동(일회용 랜덤 비밀번호 미출력) · TimescaleDB 버전 일치
      3. trader 역할 생성 · timescaledb_pre_restore() · psql -v ON_ERROR_STOP=1 복원(오류 1건 즉시 중단) · timescaledb_post_restore()
      4. V104 확장 스키마 검증 (단일 BEGIN TRANSACTION READ ONLY; ... ROLLBACK;):
         - 필수 테이블 14종 존재 (기존 5종 + 실거래/로그 5종 + V100~V103 4종)
         - V96/V102/V103/V104 핵심 컬럼 존재 (exit_decided_at, order_id, status; V104 이상이면 latency_ms 포함 4종)
         - Flyway 실패 마이그레이션 0건 및 최신 성공 버전 >= ExpectedMinFlywayVersion (기본 104, 구 백업은 103 지정 가능)
         - 보호 66세션(#522..587) id|coin_pair가 scripts/forward_aggregate/forward_config.json과 100% 일치
         - FD07 exit_reason 호환성 (public.position + paper_trading.position 미지값 0건)
         - 주요 테이블 행 수 · 전향 모의 3트랙(#607..637) · 실거래 세션 건수 요약 (금액·손익·수익률·잔액 열 0조회)
      5. finally 블록에서 임시 컨테이너 무조건 삭제 보장 (docker rm -f)

    -DryRun 지정 시 Docker 호출 0회로 파일 해시·압축 무결성·종료 마커·66세션 기준 파일·검증 계획만 확인한다.
    -TestMode 지정 시 FD08 Assert-OpsFakeBinaryInPath로 실제 시스템 Docker 호출을 원천 차단한다.

.EXAMPLE
    .\scripts\ops\run_isolated_restore_drill.ps1 `
        -BackupFile D:\private\backup_20261221_051130.sql.gz `
        -ExpectedSha256 <64자리_sha256> `
        -Image timescale/timescaledb:2.17.2-pg15 `
        -ExpectedTimescaleVersion 2.17.2
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$BackupFile,

    [Parameter(Mandatory = $true)]
    [string]$ExpectedSha256,

    [Parameter(Mandatory = $true)]
    [string]$Image,

    [Parameter(Mandatory = $true)]
    [string]$ExpectedTimescaleVersion,

    [Parameter(Mandatory = $false)]
    [int]$ExpectedMinFlywayVersion = 104,

    [Parameter(Mandatory = $false)]
    [string]$ForwardConfigPath = "",

    [Parameter(Mandatory = $false)]
    [int]$ReadyTimeoutSec = 120,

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

function Fail-Drill {
    param([string]$Message)
    throw "[FD16 복원 훈련 실패] $Message"
}

function Test-GzipAndDumpEndMarker {
    <#
    .SYNOPSIS
        외부 gzip 유틸 없이 순수 .NET GZipStream으로 압축 무결성과 PostgreSQL 덤프 종료 마커를 검증한다.
    #>
    param([Parameter(Mandatory = $true)][string]$FilePath)

    $marker = "PostgreSQL database dump complete"
    $tailWindowBytes = 16384
    $tailBuffer = New-Object System.Collections.Generic.List[byte]
    $totalUncompressed = [long]0

    $fs = [System.IO.File]::OpenRead($FilePath)
    try {
        $gz = New-Object System.IO.Compression.GZipStream($fs, [System.IO.Compression.CompressionMode]::Decompress)
        try {
            $buf = New-Object byte[] 65536
            while ($true) {
                $read = $gz.Read($buf, 0, $buf.Length)
                if ($read -le 0) { break }
                $totalUncompressed += $read
                if ($read -ge $tailWindowBytes) {
                    $tailBuffer.Clear()
                    $start = $read - $tailWindowBytes
                    for ($i = $start; $i -lt $read; $i++) { [void]$tailBuffer.Add($buf[$i]) }
                } else {
                    for ($i = 0; $i -lt $read; $i++) { [void]$tailBuffer.Add($buf[$i]) }
                    if ($tailBuffer.Count -gt $tailWindowBytes) {
                        $tailBuffer.RemoveRange(0, $tailBuffer.Count - $tailWindowBytes)
                    }
                }
            }
        } finally {
            $gz.Dispose()
        }
    } finally {
        $fs.Dispose()
    }

    if ($totalUncompressed -le 0) {
        Fail-Drill "압축 해제 크기가 0바이트입니다 (빈 덤프)."
    }

    # GZip 트레일러(마지막 4바이트 ISIZE = 원본 길이 mod 2^32) 대조로 잘린 gzip 차단
    $fileLen = (Get-Item -LiteralPath $FilePath).Length
    if ($fileLen -lt 18) {
        Fail-Drill "GZip 파일 크기가 최소 헤더/트레일러(18바이트)보다 작습니다."
    }
    $fsTail = [System.IO.File]::OpenRead($FilePath)
    try {
        [void]$fsTail.Seek(-4, [System.IO.SeekOrigin]::End)
        $isizeBytes = New-Object byte[] 4
        if ($fsTail.Read($isizeBytes, 0, 4) -ne 4) {
            Fail-Drill "GZip 트레일러(ISIZE) 읽기 실패"
        }
        $expectedIsize = [BitConverter]::ToUInt32($isizeBytes, 0)
        $actualIsizeMod = [uint32]($totalUncompressed % [long]4294967296)
        if ($expectedIsize -ne $actualIsizeMod) {
            Fail-Drill "GZip 트레일러 ISIZE 불일치(잘린 압축 파일 의심): 기대=$expectedIsize, 실제=$actualIsizeMod"
        }
    } finally {
        $fsTail.Dispose()
    }

    $tailText = [System.Text.Encoding]::UTF8.GetString($tailBuffer.ToArray())
    $lastLines = ($tailText -split "`r?`n") | Where-Object { $_ -ne "" } | Select-Object -Last 10
    $hasMarker = ($lastLines -join "`n").Contains($marker)
    if (-not $hasMarker) {
        Fail-Drill "덤프 말미 종료 마커('$marker') 없음 — 중간에 끊긴 백업입니다."
    }

    return [pscustomobject]@{
        UncompressedBytes = $totalUncompressed
        HasEndMarker      = $true
    }
}

function New-EphemeralPassword {
    $bytes = New-Object byte[] 24
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    return ([BitConverter]::ToString($bytes) -replace '-', '').ToLowerInvariant()
}

function Invoke-DockerCapture {
    param([string[]]$DockerArgs)
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $out = & docker @DockerArgs 2>&1
        $rc = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $prev
    }
    $text = (($out | ForEach-Object { $_.ToString() }) -join "`n")
    return [pscustomobject]@{ ExitCode = $rc; Output = $text }
}

function Invoke-IsolatedPsqlQuery {
    param(
        [string]$ContainerName,
        [string]$DatabaseName,
        [string]$Sql,
        [string]$Label
    )
    $res = Invoke-DockerCapture -DockerArgs @("exec", $ContainerName, "psql", "-X", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", $DatabaseName, "-tAc", $Sql)
    if ($res.ExitCode -ne 0) {
        Fail-Drill "SQL 실행 실패 ($Label, exit=$($res.ExitCode)): $($res.Output)"
    }
    return $res.Output.Trim()
}

function Invoke-IsolatedPsqlScript {
    <#
    .SYNOPSIS
        다중 SELECT 문이 포함된 SQL 스크립트를 stdin(-i)으로 전달해 모든 결과 행을 누락 없이 수집한다.
    #>
    param(
        [string]$ContainerName,
        [string]$DatabaseName,
        [string]$SqlScript,
        [string]$Label
    )
    $dockerPath = (Get-Command docker -ErrorAction Stop).Source
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $dockerPath
    $psi.Arguments = "exec -i $ContainerName psql -X -q -A -t -v ON_ERROR_STOP=1 -U postgres -d $DatabaseName"
    $psi.UseShellExecute = $false
    $psi.RedirectStandardInput = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.StandardOutputEncoding = New-Object System.Text.UTF8Encoding($false)
    $psi.StandardErrorEncoding = New-Object System.Text.UTF8Encoding($false)
    $psi.CreateNoWindow = $true

    $proc = New-Object System.Diagnostics.Process
    $proc.StartInfo = $psi
    [void]$proc.Start()

    $stdoutTask = $proc.StandardOutput.ReadToEndAsync()
    $stderrTask = $proc.StandardError.ReadToEndAsync()

    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    $lfSql = ($SqlScript -replace "`r`n", "`n")
    if (-not $lfSql.EndsWith("`n")) { $lfSql += "`n" }
    $bytes = $utf8NoBom.GetBytes($lfSql)
    try {
        $proc.StandardInput.BaseStream.Write($bytes, 0, $bytes.Length)
        $proc.StandardInput.BaseStream.Flush()
    } finally {
        $proc.StandardInput.Close()
    }

    $proc.WaitForExit()
    $stdoutText = $stdoutTask.GetAwaiter().GetResult()
    $stderrText = $stderrTask.GetAwaiter().GetResult()
    $rc = $proc.ExitCode
    $proc.Dispose()

    if ($rc -ne 0) {
        Fail-Drill "SQL 스크립트 실행 실패 ($Label, exit=$rc): $stderrText"
    }
    return $stdoutText.Trim()
}

function Invoke-StreamedGzipRestore {
    param(
        [string]$ContainerName,
        [string]$DatabaseName,
        [string]$GzPath
    )
    $dockerPath = (Get-Command docker -ErrorAction Stop).Source
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $dockerPath
    $psi.Arguments = "exec -i $ContainerName psql -X -q -v ON_ERROR_STOP=1 -U postgres -d $DatabaseName"
    $psi.UseShellExecute = $false
    $psi.RedirectStandardInput = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.StandardOutputEncoding = New-Object System.Text.UTF8Encoding($false)
    $psi.StandardErrorEncoding = New-Object System.Text.UTF8Encoding($false)
    $psi.CreateNoWindow = $true

    $proc = New-Object System.Diagnostics.Process
    $proc.StartInfo = $psi
    [void]$proc.Start()

    $stdoutTask = $proc.StandardOutput.ReadToEndAsync()
    $stderrTask = $proc.StandardError.ReadToEndAsync()

    $fs = [System.IO.File]::OpenRead($GzPath)
    try {
        $gz = New-Object System.IO.Compression.GZipStream($fs, [System.IO.Compression.CompressionMode]::Decompress)
        try {
            $gz.CopyTo($proc.StandardInput.BaseStream)
        } finally {
            $gz.Dispose()
        }
    } finally {
        $fs.Dispose()
        $proc.StandardInput.Close()
    }

    $proc.WaitForExit()
    $stdoutText = $stdoutTask.GetAwaiter().GetResult()
    $stderrText = $stderrTask.GetAwaiter().GetResult()
    $rc = $proc.ExitCode
    $proc.Dispose()

    return [pscustomobject]@{
        ExitCode = $rc
        Stdout   = $stdoutText
        Stderr   = $stderrText
    }
}

# ── 0. 파라미터 형식 검증 ──────────────────────────────────────────────────────
if ($ExpectedSha256 -notmatch '^[a-fA-F0-9]{64}$') {
    Fail-Drill "ExpectedSha256 형식이 올바르지 않습니다(64자리 16진수 필요): $ExpectedSha256"
}
if ($Image -notmatch '^[a-zA-Z0-9._/@:-]+$') {
    Fail-Drill "Image 형식이 올바르지 않습니다: $Image"
}
if ($ExpectedTimescaleVersion -notmatch '^[0-9]+(\.[0-9]+){1,3}(-[a-zA-Z0-9._-]+)?$') {
    Fail-Drill "ExpectedTimescaleVersion 형식이 올바르지 않습니다: $ExpectedTimescaleVersion"
}
if ($ExpectedMinFlywayVersion -lt 1 -or $ReadyTimeoutSec -lt 1) {
    Fail-Drill "ExpectedMinFlywayVersion 및 ReadyTimeoutSec는 양수여야 합니다."
}

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
if ([string]::IsNullOrWhiteSpace($ForwardConfigPath)) {
    $ForwardConfigPath = Join-Path $repoRoot "scripts\forward_aggregate\forward_config.json"
}

$resolvedBackup = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($BackupFile)
if (-not (Test-Path -LiteralPath $resolvedBackup -PathType Leaf)) {
    Fail-Drill "백업 파일을 찾을 수 없습니다: $resolvedBackup"
}
if (-not (Test-Path -LiteralPath $ForwardConfigPath -PathType Leaf)) {
    Fail-Drill "보호 66세션 기준 파일(forward_config.json)을 찾을 수 없습니다: $ForwardConfigPath"
}

$expected66Json = Get-Content -LiteralPath $ForwardConfigPath -Raw -Encoding UTF8 | ConvertFrom-Json
$expected66Lines = @($expected66Json.sessions | Sort-Object { [long]$_.id } | ForEach-Object { "$($_.id)|$($_.coin)" })
if ($expected66Lines.Count -ne 66) {
    Fail-Drill "forward_config.json 세션 목록이 66개가 아닙니다: $($expected66Lines.Count)개"
}

$schemaLabel = "V$ExpectedMinFlywayVersion"
$requiredColCount = if ($ExpectedMinFlywayVersion -ge 104) { 4 } else { 3 }
$v104ColRow = if ($ExpectedMinFlywayVersion -ge 104) { ",`n    ('public', 'execution_drift_log', 'latency_ms')" } else { "" }

Write-Host "=== FD16 $schemaLabel 격리 PostgreSQL 백업 복원 훈련 ===" -ForegroundColor Cyan
Write-Host "백업 사본      : $resolvedBackup"
Write-Host "대상 이미지    : $Image (기대 TimescaleDB $ExpectedTimescaleVersion)"
Write-Host "기대 Flyway    : >= V$ExpectedMinFlywayVersion"
Write-Host "격리 원칙      : --network none · 포트 비공개 · 일회용 비밀번호 · 성과/금액 0조회"
Write-Host ""

# ── 1. 파일 해시 · 압축 무결성 · 덤프 종료 마커 검증 ──────────────────────────
$backupInfo = Get-Item -LiteralPath $resolvedBackup
$actualSha = (Get-FileHash -LiteralPath $resolvedBackup -Algorithm SHA256).Hash.ToLowerInvariant()
if ($actualSha -ne $ExpectedSha256.ToLowerInvariant()) {
    Fail-Drill "SHA-256 불일치: 기대=$($ExpectedSha256.ToLowerInvariant()), 실제=$actualSha"
}
Write-Host "[OK] SHA-256 일치: $actualSha ($($backupInfo.Length) 바이트)" -ForegroundColor Green

$gzCheck = Test-GzipAndDumpEndMarker -FilePath $resolvedBackup
Write-Host "[OK] GZip 무결성 및 덤프 종료 마커 통과 (압축 해제 $($gzCheck.UncompressedBytes) 바이트)" -ForegroundColor Green

# 검증용 단일 READ ONLY SQL 정의 (금액·손익·수익률·잔액 열을 일절 조회하지 않음)
$verifySql = @'
BEGIN TRANSACTION READ ONLY;
SELECT 'TABLES_MISSING|' || coalesce(string_agg(t, ','), '')
FROM unnest(ARRAY[
    'public.flyway_schema_history',
    'paper_trading.virtual_balance',
    'paper_trading.position',
    'paper_trading."order"',
    'public.market_data_cache',
    'public.live_trading_session',
    'public.dynamic_session',
    'public.position',
    'public."order"',
    'public.strategy_log',
    'public.session_equity_snapshot',
    'public.capital_ledger_event',
    'public.execution_drift_log',
    'public.daily_health_snapshot'
]) AS t
WHERE to_regclass(t) IS NULL;

SELECT 'COLS_MISSING|' || coalesce(string_agg(c, ','), '')
FROM (VALUES
    ('paper_trading', 'position', 'exit_decided_at'),
    ('public', 'execution_drift_log', 'order_id'),
    ('public', 'daily_health_snapshot', 'status')__V104_COL_ROW__
) AS req(s, tbl, col)
CROSS JOIN LATERAL (SELECT req.s || '.' || req.tbl || '.' || req.col AS c) fmt
WHERE NOT EXISTS (
    SELECT 1 FROM information_schema.columns ic
    WHERE ic.table_schema = req.s AND ic.table_name = req.tbl AND ic.column_name = req.col
);

SELECT 'FLYWAY|latest=' || coalesce((SELECT version FROM flyway_schema_history WHERE success AND version IS NOT NULL ORDER BY installed_rank DESC LIMIT 1), 'missing')
    || '|failed=' || (SELECT count(*) FROM flyway_schema_history WHERE NOT success);

SELECT 'EXIT_REASON|unknown_v103=' || (
    SELECT count(*) FROM (
        SELECT exit_reason FROM public.position
        UNION ALL
        SELECT exit_reason FROM paper_trading.position
    ) r
    WHERE r.exit_reason IS NOT NULL
      AND r.exit_reason NOT IN ('STOP_LOSS','TAKE_PROFIT','TRAILING_STOP','TIME_STOP','STRATEGY_SIGNAL','BLACK_SWAN','FORCED_STOP','UNKNOWN','ENTRY_REJECTED')
);

SELECT 'COUNTS'
    || '|vb66=' || (SELECT count(*) FROM paper_trading.virtual_balance WHERE id BETWEEN 522 AND 587)
    || '|pos66=' || (SELECT count(*) FROM paper_trading.position WHERE session_id BETWEEN 522 AND 587)
    || '|ord66=' || (SELECT count(*) FROM paper_trading."order" WHERE session_id BETWEEN 522 AND 587)
    || '|vb_all=' || (SELECT count(*) FROM paper_trading.virtual_balance)
    || '|fwd31=' || (SELECT count(*) FROM paper_trading.virtual_balance WHERE id BETWEEN 607 AND 637)
    || '|mdc=' || (SELECT count(*) FROM public.market_data_cache)
    || '|live_sessions=' || (SELECT count(*) FROM public.live_trading_session)
    || '|dynamic_sessions=' || (SELECT count(*) FROM public.dynamic_session)
    || '|equity_snaps=' || (SELECT count(*) FROM public.session_equity_snapshot)
    || '|ledger_events=' || (SELECT count(*) FROM public.capital_ledger_event)
    || '|drift_logs=' || (SELECT count(*) FROM public.execution_drift_log)
    || '|health_snaps=' || (SELECT count(*) FROM public.daily_health_snapshot);

SELECT 'PROT66|' || coalesce(string_agg(id::text || '|' || coin_pair, ',' ORDER BY id), '')
FROM paper_trading.virtual_balance
WHERE id BETWEEN 522 AND 587;
ROLLBACK;
'@
$verifySql = $verifySql.Replace('__V104_COL_ROW__', $v104ColRow)

$executedAtKst = ([DateTimeOffset]::UtcNow.ToOffset([TimeSpan]::FromHours(9)).ToString("yyyy-MM-dd HH:mm:ss zzz"))

if ($DryRun) {
    $dryResult = [ordered]@{
        executedAtKst            = $executedAtKst
        dryRun                   = $true
        passed                   = $true
        backupFile               = $resolvedBackup
        backupBytes              = $backupInfo.Length
        uncompressedBytes        = $gzCheck.UncompressedBytes
        sha256                   = $actualSha
        image                    = $Image
        expectedTimescaleVersion = $ExpectedTimescaleVersion
        expectedMinFlywayVersion = $ExpectedMinFlywayVersion
        protected66ExpectedCount = $expected66Lines.Count
        verifySql                = $verifySql
    }
    if (-not [string]::IsNullOrWhiteSpace($ReportPath)) {
        $saved = Save-OpsReportUtf8 -Path $ReportPath -Text ($dryResult | ConvertTo-Json -Depth 5)
        Write-Host "[INFO] DryRun 리포트 저장 완료: $saved" -ForegroundColor Gray
    }
    Write-Host "[OK] FD16 $schemaLabel 격리 복원 훈련 DryRun 통과 (Docker 호출 0회)" -ForegroundColor Green
    return [pscustomobject]$dryResult
}

# ── 2. 격리 컨테이너 기동 (--network none, 포트 비노출, 일회용 비밀번호) ──────
Assert-OpsFakeBinaryInPath -Binary docker -TestMode:$TestMode

$containerName = "fd16-restore-drill-{0}-{1}" -f (Get-Date -Format "yyyyMMddHHmmss"), ([Guid]::NewGuid().ToString("N").Substring(0, 8))
$dbName = "restore_check"
$tmpPw = New-EphemeralPassword
$containerCreated = $false

try {
    $containerCreated = $true
    $runRes = Invoke-DockerCapture -DockerArgs @(
        "run", "-d",
        "--name", $containerName,
        "--network", "none",
        "-e", "POSTGRES_PASSWORD=$tmpPw",
        "-e", "POSTGRES_DB=$dbName",
        $Image
    )
    $tmpPw = $null
    if ($runRes.ExitCode -ne 0) {
        Fail-Drill "격리 컨테이너 기동 실패 (exit=$($runRes.ExitCode)): $($runRes.Output)"
    }

    $ready = $false
    for ($i = 1; $i -le $ReadyTimeoutSec; $i++) {
        $logsRes = Invoke-DockerCapture -DockerArgs @("logs", $containerName)
        $pgReady = Invoke-DockerCapture -DockerArgs @("exec", $containerName, "pg_isready", "-U", "postgres", "-q")
        if ($logsRes.Output -match "PostgreSQL init process complete" -and $pgReady.ExitCode -eq 0) {
            $ready = $true
            break
        }
        Start-Sleep -Seconds 1
    }
    if (-not $ready) {
        Fail-Drill "격리 컨테이너 준비 ${ReadyTimeoutSec}초 초과"
    }

    $actualTsdb = Invoke-IsolatedPsqlQuery -ContainerName $containerName -DatabaseName $dbName -Sql "SELECT extversion FROM pg_extension WHERE extname='timescaledb'" -Label "TimescaleDB 버전"
    $actualPg = Invoke-IsolatedPsqlQuery -ContainerName $containerName -DatabaseName $dbName -Sql "SHOW server_version" -Label "PostgreSQL 버전"
    if ($actualTsdb -ne $ExpectedTimescaleVersion) {
        Fail-Drill "TimescaleDB 버전 불일치: 기대=$ExpectedTimescaleVersion, 실제=$actualTsdb"
    }
    Write-Host "[OK] 격리 컨테이너 준비 완료: $Image · PostgreSQL $actualPg · TimescaleDB $actualTsdb (--network none)" -ForegroundColor Green

    # ── 3. 복원 실행 (ON_ERROR_STOP=1, 오류 1건 즉시 실패) ────────────────────
    [void](Invoke-IsolatedPsqlQuery -ContainerName $containerName -DatabaseName $dbName -Sql "CREATE ROLE trader LOGIN" -Label "trader 역할 생성")
    [void](Invoke-IsolatedPsqlQuery -ContainerName $containerName -DatabaseName $dbName -Sql "SELECT timescaledb_pre_restore()" -Label "timescaledb_pre_restore")

    Write-Host "복원 중… (덤프 크기에 따라 수 분 걸릴 수 있습니다)"
    $restoreRes = Invoke-StreamedGzipRestore -ContainerName $containerName -DatabaseName $dbName -GzPath $resolvedBackup
    if ($restoreRes.ExitCode -ne 0) {
        $tailErr = (($restoreRes.Stderr -split "`r?`n") | Select-Object -Last 20) -join "`n"
        Fail-Drill "복원 실패 (ON_ERROR_STOP, exit=$($restoreRes.ExitCode)):`n$tailErr"
    }
    if ($restoreRes.Stderr -match "(?m)\bERROR:") {
        $errLines = (($restoreRes.Stderr -split "`r?`n") | Where-Object { $_ -match "\bERROR:" } | Select-Object -First 20) -join "`n"
        Fail-Drill "복원 표준 오류에 ERROR 감지:`n$errLines"
    }

    [void](Invoke-IsolatedPsqlQuery -ContainerName $containerName -DatabaseName $dbName -Sql "SELECT timescaledb_post_restore()" -Label "timescaledb_post_restore")
    Write-Host "[OK] 복원 완료 (오류 0건)" -ForegroundColor Green

    # ── 4. V103 스키마 · 66세션 식별자 · FD07 exit_reason · 행 수 검증 ────────
    $verifyOut = Invoke-IsolatedPsqlScript -ContainerName $containerName -DatabaseName $dbName -SqlScript $verifySql -Label "V103 스키마·식별자·행수 검증"
    $lines = @($verifyOut -split "`r?`n" | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })

    $tablesLine = ($lines | Where-Object { $_ -like "TABLES_MISSING|*" } | Select-Object -First 1)
    $colsLine   = ($lines | Where-Object { $_ -like "COLS_MISSING|*" } | Select-Object -First 1)
    $flywayLine = ($lines | Where-Object { $_ -like "FLYWAY|*" } | Select-Object -First 1)
    $exitLine   = ($lines | Where-Object { $_ -like "EXIT_REASON|*" } | Select-Object -First 1)
    $countsLine = ($lines | Where-Object { $_ -like "COUNTS|*" } | Select-Object -First 1)
    $prot66Line = ($lines | Where-Object { $_ -like "PROT66|*" } | Select-Object -First 1)

    if (-not $tablesLine -or -not $colsLine -or -not $flywayLine -or -not $exitLine -or -not $countsLine -or -not $prot66Line) {
        Fail-Drill "검증 출력 계약 누락:`n$verifyOut"
    }

    $missingTables = $tablesLine.Substring("TABLES_MISSING|".Length).Trim()
    if ($missingTables -ne "") {
        Fail-Drill "필수 테이블 누락: $missingTables"
    }
    $missingCols = $colsLine.Substring("COLS_MISSING|".Length).Trim()
    if ($missingCols -ne "") {
        Fail-Drill "V96~$schemaLabel 필수 컬럼 누락: $missingCols"
    }

    if ($flywayLine -notmatch '^FLYWAY\|latest=([^|]+)\|failed=([0-9]+)$') {
        Fail-Drill "Flyway 출력 형식 오류: $flywayLine"
    }
    $latestMig = $Matches[1]
    $failedMig = [int]$Matches[2]
    if ($failedMig -ne 0) {
        Fail-Drill "실패한 Flyway 마이그레이션 존재: ${failedMig}건"
    }
    if ($latestMig -notmatch '^([0-9]+)(?:\.[0-9]+)*$' -or [int]$Matches[1] -lt $ExpectedMinFlywayVersion) {
        Fail-Drill "Flyway 최신 버전 미달: 실제=$latestMig, 기대>=$ExpectedMinFlywayVersion"
    }

    if ($exitLine -notmatch '^EXIT_REASON\|unknown_v103=([0-9]+)$') {
        Fail-Drill "FD07 exit_reason 출력 형식 오류: $exitLine"
    }
    $unknownExitReasons = [int]$Matches[1]
    if ($unknownExitReasons -ne 0) {
        Fail-Drill "V103 미지원 exit_reason 감지: ${unknownExitReasons}건"
    }

    $actual66Raw = $prot66Line.Substring("PROT66|".Length).Trim()
    $actual66Lines = if ($actual66Raw -eq "") { @() } else { @($actual66Raw -split ",") }
    if ($actual66Lines.Count -ne 66 -or (($expected66Lines -join ",") -ne ($actual66Lines -join ","))) {
        Fail-Drill "보호 66세션 식별자(#522..587 id|coin_pair) 불일치 (기대=66, 복원=$($actual66Lines.Count))"
    }

    $countsMap = [ordered]@{}
    foreach ($part in ($countsLine.Substring("COUNTS|".Length) -split "\|")) {
        if ($part -notmatch '^([a-z0-9_]+)=([0-9]+)$') {
            Fail-Drill "행 수 집계 항목 형식 오류: $part"
        }
        $countsMap[$Matches[1]] = [long]$Matches[2]
    }

    Write-Host "[OK] $schemaLabel 필수 테이블 14종 및 핵심 컬럼 ${requiredColCount}종 존재" -ForegroundColor Green
    Write-Host "[OK] Flyway 최신 V$latestMig (실패 0건) · FD07 exit_reason 미지값 0건" -ForegroundColor Green
    Write-Host "[OK] 보호 66세션 식별자(#522..587 id|coin_pair) 66/66 일치" -ForegroundColor Green
    Write-Host "=== 주요 테이블 행 수 (성과·금액 열 미조회) ==="
    foreach ($k in $countsMap.Keys) {
        Write-Host ("  {0,-18}: {1}" -f $k, $countsMap[$k])
    }

    $summary = [ordered]@{
        executedAtKst            = $executedAtKst
        dryRun                   = $false
        passed                   = $true
        backupFile               = $resolvedBackup
        backupBytes              = $backupInfo.Length
        uncompressedBytes        = $gzCheck.UncompressedBytes
        sha256                   = $actualSha
        image                    = $Image
        postgresVersion          = $actualPg
        timescaleVersion         = $actualTsdb
        flywayLatestVersion      = $latestMig
        flywayFailedMigrations   = $failedMig
        unknownExitReasonsV103   = $unknownExitReasons
        protected66Verified      = $true
        rowCounts                = $countsMap
    }

    if (-not [string]::IsNullOrWhiteSpace($ReportPath)) {
        $saved = Save-OpsReportUtf8 -Path $ReportPath -Text ($summary | ConvertTo-Json -Depth 5)
        Write-Host "[INFO] 복원 훈련 리포트 저장 완료: $saved" -ForegroundColor Gray
    }

    Write-Host "[OK] FD16 $schemaLabel 격리 복원 훈련 성공 (해시·압축·복원·스키마14종·66세션·FD07·행수, 성과 계산 없음)" -ForegroundColor Green
    return [pscustomobject]$summary
} finally {
    $tmpPw = $null
    if ($containerCreated) {
        [void](Invoke-DockerCapture -DockerArgs @("rm", "-f", $containerName))
    }
}
