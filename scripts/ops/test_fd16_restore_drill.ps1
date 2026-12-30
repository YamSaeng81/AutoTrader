# FD16 3차 self-test: V103 격리 복원 훈련 + FD08 백업 무결성 연동. 실제 SSH 0회, 실제 Docker 0회.
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$sw = [Diagnostics.Stopwatch]::StartNew()
$drill = Join-Path $PSScriptRoot 'run_isolated_restore_drill.ps1'
$verify = Join-Path $PSScriptRoot 'verify_backup_integrity.ps1'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$forwardConfig = Join-Path $repoRoot 'scripts\forward_aggregate\forward_config.json'

$script:pass = 0
$script:results = New-Object System.Collections.Generic.List[string]
function Assert-Fd16([bool]$Condition, [string]$Message) {
    if (-not $Condition) { throw "FAIL: $Message" }
    $script:pass++
    $script:results.Add("PASS: $Message")
}
function Get-ThrownMessage([scriptblock]$Block) {
    try { & $Block | Out-Null; return $null } catch { return $_.Exception.Message }
}

# ── C. BOM / PS 5.1 파서 ──────────────────────────────────────────────
foreach ($path in @($verify, $drill, $PSCommandPath)) {
    $bytes = [IO.File]::ReadAllBytes($path)
    Assert-Fd16 ($bytes.Length -gt 3 -and $bytes[0] -eq 239 -and $bytes[1] -eq 187 -and $bytes[2] -eq 191) "UTF-8 BOM: $(Split-Path -Leaf $path)"
    $tokens = $null; $errors = $null
    [Management.Automation.Language.Parser]::ParseFile($path, [ref]$tokens, [ref]$errors) | Out-Null
    Assert-Fd16 ($errors.Count -eq 0) "PS 파서 오류 0건: $(Split-Path -Leaf $path)"
}

$script:sshCalls = 0
function ssh { $script:sshCalls++; throw 'SSH forbidden in FD16 self-test' }

$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$work = Join-Path ([IO.Path]::GetTempPath()) ('fd16-' + [Guid]::NewGuid().ToString('N'))
$bin = Join-Path $work 'bin'
[IO.Directory]::CreateDirectory($bin) | Out-Null
$oldPath = $env:PATH; $oldBin = $env:CAT_OPS_TEST_BIN_DIR; $oldMode = $env:CAT_OPS_TEST_MODE

function New-GzipFile([string]$Path, [string]$Text) {
    $fs = [IO.File]::Create($Path)
    try {
        $gz = New-Object IO.Compression.GZipStream($fs, [IO.Compression.CompressionMode]::Compress)
        try { $b = $utf8NoBom.GetBytes($Text); $gz.Write($b, 0, $b.Length) } finally { $gz.Dispose() }
    } finally { $fs.Dispose() }
}
function Get-Sha([string]$Path) { (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant() }

try {
    $img = 'timescale/timescaledb:2.17.2-pg15'
    $ver = '2.17.2'
    $good = Join-Path $work 'good.sql.gz'
    New-GzipFile $good "--`n-- PostgreSQL database dump`n--`nSET client_encoding = 'UTF8';`nSELECT 1;`n--`n-- PostgreSQL database dump complete`n--`n"
    $goodSha = Get-Sha $good

    # ── A1. 인자 검증 ──────────────────────────────────────────────────
    $m = Get-ThrownMessage { & $drill -BackupFile $good -ExpectedSha256 'xyz' -Image $img -ExpectedTimescaleVersion $ver -DryRun 6>$null }
    Assert-Fd16 ($m -like '*ExpectedSha256*') 'A1 잘못된 SHA256 거절'
    $m = Get-ThrownMessage { & $drill -BackupFile $good -ExpectedSha256 $goodSha -Image 'bad image;rm' -ExpectedTimescaleVersion $ver -DryRun 6>$null }
    Assert-Fd16 ($m -like '*Image*') 'A1 잘못된 Image 거절'
    $m = Get-ThrownMessage { & $drill -BackupFile $good -ExpectedSha256 $goodSha -Image $img -ExpectedTimescaleVersion 'abc' -DryRun 6>$null }
    Assert-Fd16 ($m -like '*ExpectedTimescaleVersion*') 'A1 잘못된 Version 거절'
    $m = Get-ThrownMessage { & $drill -BackupFile (Join-Path $work 'nope.sql.gz') -ExpectedSha256 $goodSha -Image $img -ExpectedTimescaleVersion $ver -DryRun 6>$null }
    Assert-Fd16 ($m -like '*백업 파일을 찾을 수 없습니다*') 'A1 존재하지 않는 파일 거절'

    # ── A2. 파일 무결성 실패 ───────────────────────────────────────────
    $m = Get-ThrownMessage { & $drill -BackupFile $good -ExpectedSha256 ('0' * 64) -Image $img -ExpectedTimescaleVersion $ver -DryRun 6>$null }
    Assert-Fd16 ($m -like '*SHA-256 불일치*') 'A2 SHA-256 불일치 실패'
    $bad = Join-Path $work 'corrupt.sql.gz'
    [IO.File]::WriteAllBytes($bad, $utf8NoBom.GetBytes('this is not a gzip stream at all'))
    $m = Get-ThrownMessage { & $drill -BackupFile $bad -ExpectedSha256 (Get-Sha $bad) -Image $img -ExpectedTimescaleVersion $ver -DryRun 6>$null }
    Assert-Fd16 ($null -ne $m) "A2 손상된 gzip 실패 ($m)"
    $empty = Join-Path $work 'empty.sql.gz'
    New-GzipFile $empty ''
    $m = Get-ThrownMessage { & $drill -BackupFile $empty -ExpectedSha256 (Get-Sha $empty) -Image $img -ExpectedTimescaleVersion $ver -DryRun 6>$null }
    Assert-Fd16 ($m -like '*빈 덤프*') 'A2 빈 덤프 실패'
    $nomark = Join-Path $work 'nomarker.sql.gz'
    New-GzipFile $nomark "--`n-- PostgreSQL database dump`n--`nSELECT 1;`n"
    $m = Get-ThrownMessage { & $drill -BackupFile $nomark -ExpectedSha256 (Get-Sha $nomark) -Image $img -ExpectedTimescaleVersion $ver -DryRun 6>$null }
    Assert-Fd16 ($m -like '*종료 마커*') 'A2 종료 마커 누락 실패'

    # ── A3. 정상 DryRun + 리포트 ───────────────────────────────────────
    $dryReport = Join-Path $work 'dry.json'
    $dr = & $drill -BackupFile $good -ExpectedSha256 $goodSha.ToUpperInvariant() -Image $img -ExpectedTimescaleVersion $ver -DryRun -ReportPath $dryReport 6>$null
    Assert-Fd16 ($dr.dryRun -and $dr.passed -and $dr.sha256 -eq $goodSha -and $dr.protected66ExpectedCount -eq 66) 'A3 정상 DryRun 통과'
    $dj = [IO.File]::ReadAllText($dryReport) | ConvertFrom-Json
    Assert-Fd16 ($dj.passed -and $dj.dryRun -and $dj.sha256 -eq $goodSha) 'A3 DryRun JSON 리포트 저장'

    # ── A4. 정적 규약 ──────────────────────────────────────────────────
    $sql = $dr.verifySql
    foreach ($col in @('realized_pnl','unrealized_pnl','available_krw','initial_capital','invested_krw','total_asset','return_pct')) {
        Assert-Fd16 ($sql -notmatch "(?i)\b$col\b") "A4 verifySql 성과/금액 컬럼 0건: $col"
    }
    Assert-Fd16 (([regex]::Matches($sql, 'BEGIN TRANSACTION READ ONLY;')).Count -eq 1 -and ([regex]::Matches($sql, 'ROLLBACK;')).Count -eq 1) 'A4 BEGIN TRANSACTION READ ONLY + ROLLBACK 각 1회'
    Assert-Fd16 ($sql -notmatch '(?i)\b(INSERT|UPDATE|DELETE|ALTER|CREATE|DROP|COMMIT|TRUNCATE)\b') 'A4 verifySql 변경 구문 0건'
    $drillText = [IO.File]::ReadAllText($drill)
    $runBlock = [regex]::Match($drillText, '"run", "-d",[\s\S]*?\$Image').Value
    Assert-Fd16 ($runBlock -match '"--network", "none"') 'A4 docker run --network none'
    Assert-Fd16 ($runBlock -notmatch '"-p"|"--publish|"-P"') 'A4 docker run 포트 공개 없음'

    # ── A5. 가짜 docker.cmd 대역 ───────────────────────────────────────
    $fakeDocker = @'
@echo off
set "D=%~dp0"
>>"%D%calls.log" echo(%*
if "%~1"=="run" goto run
if "%~1"=="logs" goto logs
if "%~1"=="rm" goto rm
if "%~1"=="exec" goto exec
exit /b 9
:run
if exist "%D%run_fail.flag" exit /b 1
echo fakecontainerid0001
exit /b 0
:logs
echo PostgreSQL init process complete; ready for start up.
exit /b 0
:rm
exit /b 0
:exec
if "%~2"=="-i" goto execi
if "%~3"=="pg_isready" exit /b 0
echo(%* | findstr /C:"extversion" >nul && goto tsdb
echo(%* | findstr /C:"server_version" >nul && goto pgver
exit /b 0
:tsdb
type "%D%tsdb.txt"
exit /b 0
:pgver
echo 15.10
exit /b 0
:execi
findstr /R "^" >nul
if "%~7"=="-A" goto verify
if exist "%D%restore_err.txt" goto restorefail
exit /b 0
:restorefail
type "%D%restore_err.txt" 1>&2
exit /b 3
:verify
type "%D%verify.txt"
exit /b 0
'@
    [IO.File]::WriteAllText((Join-Path $bin 'docker.cmd'), ($fakeDocker -replace "`r?`n", "`r`n"), [Text.Encoding]::ASCII)

    $cfg = Get-Content -LiteralPath $forwardConfig -Raw -Encoding UTF8 | ConvertFrom-Json
    $exp66 = @($cfg.sessions | Sort-Object { [long]$_.id } | ForEach-Object { "$($_.id)|$($_.coin)" })
    Assert-Fd16 ($exp66.Count -eq 66) 'A5 forward_config.json 66세션 기준 로드'
    function New-VerifyText([string]$Tables = '', [string]$Cols = '', [string]$Flyway = '104', [int]$Unknown = 0, [string[]]$Prot = $exp66) {
        @("TABLES_MISSING|$Tables", "COLS_MISSING|$Cols", "FLYWAY|latest=$Flyway|failed=0", "EXIT_REASON|unknown_v103=$Unknown",
          'COUNTS|vb66=66|pos66=120|ord66=240|vb_all=140|fwd31=31|mdc=5000|live_sessions=3|dynamic_sessions=2|equity_snaps=10|ledger_events=4|drift_logs=7|health_snaps=5',
          ('PROT66|' + ($Prot -join ','))) -join "`n"
    }
    function Set-FakeScenario([string]$Tsdb = '2.17.2', [string]$Verify = (New-VerifyText), [string]$RestoreErr = $null) {
        foreach ($f in @('calls.log','restore_err.txt')) { $p = Join-Path $bin $f; if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p } }
        [IO.File]::WriteAllText((Join-Path $bin 'tsdb.txt'), "$Tsdb`r`n", $utf8NoBom)
        [IO.File]::WriteAllText((Join-Path $bin 'verify.txt'), "$Verify`n", $utf8NoBom)
        if ($RestoreErr) { [IO.File]::WriteAllText((Join-Path $bin 'restore_err.txt'), "$RestoreErr`r`n", $utf8NoBom) }
    }
    function Get-Calls { $p = Join-Path $bin 'calls.log'; if (Test-Path -LiteralPath $p) { [IO.File]::ReadAllText($p) } else { '' } }

    $env:PATH = "$bin;$oldPath"
    $env:CAT_OPS_TEST_BIN_DIR = $bin
    $env:CAT_OPS_TEST_MODE = '1'
    Assert-Fd16 ((Get-Command docker).Source -like "$bin*") 'A5 PATH 첫 docker = 가짜 docker.cmd'

    # 정상 V104 전체 복원 (기본값 104: 14테이블·4컬럼 포함 latency_ms)
    Set-FakeScenario
    $fullReport = Join-Path $work 'full.json'
    $raw = @(& $drill -BackupFile $good -ExpectedSha256 $goodSha -Image $img -ExpectedTimescaleVersion $ver -TestMode -ReportPath $fullReport 6>&1)
    $res = $raw | Where-Object { $_ -is [pscustomobject] -and $_.PSObject.Properties['passed'] } | Select-Object -Last 1
    $hostText = ($raw | ForEach-Object { "$_" }) -join "`n"
    $calls = Get-Calls
    Assert-Fd16 ($res.passed -and -not $res.dryRun -and $res.timescaleVersion -eq $ver -and $res.postgresVersion -eq '15.10') 'A5 정상 복원 통과 (TimescaleDB 일치)'
    Assert-Fd16 ($hostText -like '*V104 필수 테이블 14종 및 핵심 컬럼 4종*') 'A5 14테이블·4컬럼(V104 latency_ms 포함) 확인'
    Assert-Fd16 ($res.flywayLatestVersion -eq '104' -and $res.flywayFailedMigrations -eq 0) 'A5 Flyway 104 / failed=0'
    Assert-Fd16 ($res.protected66Verified -and $hostText -like '*66/66 일치*') 'A5 66세션 forward_config.json 일치'
    Assert-Fd16 ($res.unknownExitReasonsV103 -eq 0) 'A5 exit_reason unknown=0'
    Assert-Fd16 ($res.rowCounts.Count -eq 12 -and $res.rowCounts['vb66'] -eq 66 -and $res.rowCounts['fwd31'] -eq 31) 'A5 행수 집계 12항목'
    $fj = [IO.File]::ReadAllText($fullReport) | ConvertFrom-Json
    Assert-Fd16 ($fj.passed -and $fj.protected66Verified -and $fj.rowCounts.vb66 -eq 66) 'A5 JSON 리포트 저장'
    Assert-Fd16 ($calls -match '(?m)^run -d --name fd16-restore-drill-\S+ --network none ' -and $calls -notmatch '(?m)^run .* -p ') 'A5 docker run --network none, -p 없음'
    Assert-Fd16 ($calls -match '(?m)^rm -f fd16-restore-drill-') 'A5 docker rm -f 정리 호출'
    $pw = [regex]::Match($calls, 'POSTGRES_PASSWORD=([0-9a-f]+)').Groups[1].Value
    Assert-Fd16 ($pw.Length -eq 48 -and -not $hostText.Contains($pw) -and -not ([IO.File]::ReadAllText($fullReport)).Contains($pw)) 'A5 임시 비밀번호 출력/리포트 미노출'

    # 구 V103 백업 하위 호환 (-ExpectedMinFlywayVersion 103 지정 시 3컬럼·Flyway 103 통과)
    Set-FakeScenario -Verify (New-VerifyText -Flyway '103')
    $raw103 = @(& $drill -BackupFile $good -ExpectedSha256 $goodSha -Image $img -ExpectedTimescaleVersion $ver -ExpectedMinFlywayVersion 103 -TestMode 6>&1)
    $res103 = $raw103 | Where-Object { $_ -is [pscustomobject] -and $_.PSObject.Properties['passed'] } | Select-Object -Last 1
    $host103 = ($raw103 | ForEach-Object { "$_" }) -join "`n"
    Assert-Fd16 ($res103.passed -and $res103.flywayLatestVersion -eq '103' -and $host103 -like '*V103 필수 테이블 14종 및 핵심 컬럼 3종*') 'A5b 구 V103 백업 하위 호환 통과'

    # DryRun SQL 에 V104 latency_ms 포함 여부 (기본 104 vs 103)
    $dry104 = (& $drill -BackupFile $good -ExpectedSha256 $goodSha -Image $img -ExpectedTimescaleVersion $ver -DryRun -TestMode 6>$null)
    $dry103 = (& $drill -BackupFile $good -ExpectedSha256 $goodSha -Image $img -ExpectedTimescaleVersion $ver -ExpectedMinFlywayVersion 103 -DryRun -TestMode 6>$null)
    Assert-Fd16 ($dry104.verifySql.Contains('latency_ms') -and -not $dry103.verifySql.Contains('latency_ms')) 'A5c DryRun SQL V104/V103 컬럼 분기'

    # 실패 경로 7종
    $prot65 = @($exp66 | Select-Object -First 65)
    $cases = @(
        @{ Name = 'TimescaleDB 버전 불일치'; Tsdb = '2.16.1'; Verify = (New-VerifyText); Err = $null; Expect = '*TimescaleDB 버전 불일치*' },
        @{ Name = '복원 ERROR:'; Tsdb = '2.17.2'; Verify = (New-VerifyText); Err = 'ERROR:  relation "public.position" already exists'; Expect = '*복원 실패*ERROR:*' },
        @{ Name = '필수 테이블 누락'; Tsdb = '2.17.2'; Verify = (New-VerifyText -Tables 'public.daily_health_snapshot'); Err = $null; Expect = '*필수 테이블 누락*' },
        @{ Name = 'V104 latency_ms 컬럼 누락'; Tsdb = '2.17.2'; Verify = (New-VerifyText -Cols 'public.execution_drift_log.latency_ms'); Err = $null; Expect = '*필수 컬럼 누락*latency_ms*' },
        @{ Name = '66세션 불일치'; Tsdb = '2.17.2'; Verify = (New-VerifyText -Prot $prot65); Err = $null; Expect = '*66세션*불일치*' },
        @{ Name = 'FD07 exit_reason unknown=1'; Tsdb = '2.17.2'; Verify = (New-VerifyText -Unknown 1); Err = $null; Expect = '*exit_reason 감지*' },
        @{ Name = 'Flyway 103 미달(V104 기본 기준)'; Tsdb = '2.17.2'; Verify = (New-VerifyText -Flyway '103'); Err = $null; Expect = '*Flyway 최신 버전 미달*' }
    )
    foreach ($c in $cases) {
        Set-FakeScenario -Tsdb $c.Tsdb -Verify $c.Verify -RestoreErr $c.Err
        $m = Get-ThrownMessage { & $drill -BackupFile $good -ExpectedSha256 $goodSha -Image $img -ExpectedTimescaleVersion $ver -TestMode 6>$null }
        Assert-Fd16 ($m -like $c.Expect) "A5 실패 경로: $($c.Name)"
        Assert-Fd16 ((Get-Calls) -match '(?m)^rm -f fd16-restore-drill-') "A5 실패 후 docker rm -f 정리: $($c.Name)"
    }

    # TestMode 가드: 가짜 디렉터리 밖 docker 거절
    $env:CAT_OPS_TEST_BIN_DIR = Join-Path $work 'other'
    $m = Get-ThrownMessage { & $drill -BackupFile $good -ExpectedSha256 $goodSha -Image $img -ExpectedTimescaleVersion $ver -TestMode 6>$null }
    Assert-Fd16 ($m -like '*outside test directory*') 'A5 TestMode 허용 디렉터리 밖 docker 차단'
    $env:CAT_OPS_TEST_BIN_DIR = $bin

    # ── B. verify_backup_integrity.ps1 ─────────────────────────────────
    $vReport = Join-Path $work 'verify.json'
    & $verify -SshHost localhost -SshUser fd16 -SshPort 22 -DryRun -TestMode -ReportPath $vReport 6>$null | Out-Null
    Assert-Fd16 ($LASTEXITCODE -eq 0) 'B1 DryRun 종료코드 0'
    $vj = [IO.File]::ReadAllText($vReport) | ConvertFrom-Json
    Assert-Fd16 ($vj.dryRun -and $vj.passed -and $vj.exitCode -eq 0 -and $vj.remoteCommand -like '*base64 -d*') 'B1 DryRun JSON 리포트 저장'
    foreach ($prod in @('yhpapa.iptime.org', 'YHPAPA.IPTIME.ORG.')) {
        $m = Get-ThrownMessage { & $verify -SshHost $prod -SshUser fd16 -DryRun -TestMode 6>$null }
        Assert-Fd16 ($m -like '*Production target forbidden*') "B2 TestMode 운영 호스트 차단: $prod"
    }
    $m = Get-ThrownMessage { & $verify -SshHost localhost -SshUser fd16 -RemoteBackupSubdir 'a/../etc' -DryRun -TestMode 6>$null }
    Assert-Fd16 ($m -like '*RemoteBackupSubdir*') 'B3 .. 포함 RemoteBackupSubdir 거절'
    $m = Get-ThrownMessage { & $verify -SshHost localhost -SshUser fd16 -RemoteComposeSubdir '../x' -DryRun -TestMode 6>$null }
    Assert-Fd16 ($m -like '*RemoteComposeSubdir*') 'B3 .. 포함 RemoteComposeSubdir 거절'
    $vText = [IO.File]::ReadAllText($verify)
    foreach ($req in @('BEGIN TRANSACTION READ ONLY;', 'ROLLBACK;', 'gzip -t', 'PostgreSQL database dump complete', 'db_image_digest', 'timescaledb_version')) {
        Assert-Fd16 ($vText.Contains($req)) "B4 원격 스크립트 계약: $req"
    }
    Assert-Fd16 ($vText.Contains('Invoke-OpsRemoteBashReadOnly')) 'B4 FD08 1-SSH 실행 경계 경유'

    Assert-Fd16 ($script:sshCalls -eq 0) '실제 SSH 호출 0회'
    $sw.Stop()
    foreach ($r in $script:results) { Write-Output $r }
    Write-Output ("FD16 PASS: {0} checks; PowerShell {1}; SSH calls=0; real Docker calls=0; elapsed={2:N2}s" -f $script:pass, $PSVersionTable.PSVersion, $sw.Elapsed.TotalSeconds)
} finally {
    $env:PATH = $oldPath; $env:CAT_OPS_TEST_BIN_DIR = $oldBin; $env:CAT_OPS_TEST_MODE = $oldMode
    Remove-Item function:ssh -ErrorAction SilentlyContinue
    if (Test-Path -LiteralPath $work) { Remove-Item -LiteralPath $work -Recurse -Force }
}
