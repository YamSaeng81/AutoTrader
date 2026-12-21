<#
.SYNOPSIS
    report_december_evaluation_prod.ps1 오프라인 회귀 테스트 (실제 SSH 0회, Windows PowerShell 5.1).
.DESCRIPTION
    파서/BOM, 파라미터 검증, DryRun SQL 계약, 가짜 ssh.cmd 대역 실행을 검사한다.
    운영 호스트에는 어떤 경우에도 접속하지 않는다(-TestMode + 가짜 호스트 + CAT_OPS_TEST_BIN_DIR).
#>
$ErrorActionPreference = 'Stop'
$sw = [Diagnostics.Stopwatch]::StartNew()
$here = $PSScriptRoot
$target = Join-Path $here 'report_december_evaluation_prod.ps1'
$self = $MyInvocation.MyCommand.Path
$fakeHost = 'fake-host.invalid'

$script:pass = 0
$script:fail = 0
function Test-Case {
    param([string]$Name, [scriptblock]$Body)
    try {
        $ok = & $Body
        if ($ok -eq $false) { throw 'assertion false' }
        $script:pass++
        Write-Host "[PASS] $Name" -ForegroundColor Green
    } catch {
        $script:fail++
        Write-Host "[FAIL] $Name :: $($_.Exception.Message)" -ForegroundColor Red
    }
}
function Test-Throws {
    param([scriptblock]$Body, [string]$Pattern = '.')
    try { & $Body *> $null } catch {
        if ($_.Exception.Message -match $Pattern) { return $true }
        throw "다른 예외: $($_.Exception.Message)"
    }
    throw '예외가 발생하지 않음'
}
function Test-NoBomUtf8 {
    param([string]$Path)
    $b = [IO.File]::ReadAllBytes($Path)
    if ($b.Length -ge 3 -and $b[0] -eq 0xEF -and $b[1] -eq 0xBB -and $b[2] -eq 0xBF) { throw "BOM 존재: $Path" }
    $strict = New-Object System.Text.UTF8Encoding($false, $true)
    return $strict.GetString($b)
}

$tmp = Join-Path ([IO.Path]::GetTempPath()) ('dec_eval_test_' + [Guid]::NewGuid().ToString('N'))
[IO.Directory]::CreateDirectory($tmp) | Out-Null
$savedPath = $env:PATH
$savedBin = $env:CAT_OPS_TEST_BIN_DIR
$savedMode = $env:CAT_OPS_TEST_MODE

try {
    # ---- 1) BOM / PS 5.1 파서 ----
    foreach ($f in @($target, $self)) {
        $leaf = Split-Path -Leaf $f
        Test-Case "1) BOM 존재: $leaf" {
            $b = [IO.File]::ReadAllBytes($f)
            ($b[0] -eq 0xEF -and $b[1] -eq 0xBB -and $b[2] -eq 0xBF)
        }
        Test-Case "1) 파서 오류 0건: $leaf" {
            $tokens = $null; $errs = $null
            [void][System.Management.Automation.Language.Parser]::ParseFile($f, [ref]$tokens, [ref]$errs)
            if ($errs.Count -gt 0) { throw ($errs | ForEach-Object { $_.Message }) -join '; ' }
            $true
        }
    }

    # ---- 2) 파라미터 검증 ----
    Test-Case '2) 잘못된 PeriodStartKst 형식 거절' {
        Test-Throws { & $target -DryRun -TestMode -SshHost $fakeHost -PeriodStartKst '2026/12/01' } 'PeriodStartKst'
    }
    Test-Case '2) PeriodStartKst SQL 인젝션 시도 거절' {
        Test-Throws { & $target -DryRun -TestMode -SshHost $fakeHost -PeriodStartKst "2026-12-01 00:00:00'; DROP TABLE--" } 'PeriodStartKst'
    }
    Test-Case '2) PeriodEndKst SQL 인젝션 시도 거절' {
        Test-Throws { & $target -DryRun -TestMode -SshHost $fakeHost -PeriodEndKst "2027-01-01 00:00:00' OR '1'='1" } 'PeriodEndKst'
    }
    Test-Case '2) PeriodStartKst 끝 개행 우회 거절' {
        Test-Throws { & $target -DryRun -TestMode -SshHost $fakeHost -PeriodStartKst "2026-12-01 00:00:00`n" } '.'
    }
    Test-Case '2) PeriodStartKst >= PeriodEndKst 거절(같음)' {
        Test-Throws { & $target -DryRun -TestMode -SshHost $fakeHost -PeriodStartKst '2026-12-10 00:00:00' -PeriodEndKst '2026-12-10 00:00:00' } '이전 시각'
    }
    Test-Case '2) PeriodStartKst > PeriodEndKst 거절' {
        Test-Throws { & $target -DryRun -TestMode -SshHost $fakeHost -PeriodStartKst '2026-12-20 00:00:00' -PeriodEndKst '2026-12-10 00:00:00' } '이전 시각'
    }
    Test-Case '2) -TestMode 운영 호스트 yhpapa.iptime.org 차단' {
        Test-Throws { & $target -DryRun -TestMode -SshHost 'yhpapa.iptime.org' } 'Production target forbidden'
    }
    Test-Case '2) -TestMode 운영 호스트(끝 점) 차단' {
        Test-Throws { & $target -DryRun -TestMode -SshHost 'yhpapa.iptime.org.' } 'Production target forbidden'
    }

    # ---- 3) DryRun ----
    $dryPath = Join-Path $tmp 'dry\report.txt'
    $res = $null
    Test-Case '3) DryRun 정상 종료(SSH 0회) 및 SavePath 저장' {
        # PATH에 ssh가 잡히더라도 DryRun은 호출하지 않는다. 호출 시 실패하도록 함정 ssh.cmd를 둔다.
        $trap = Join-Path $tmp 'trap'
        [IO.Directory]::CreateDirectory($trap) | Out-Null
        [IO.File]::WriteAllText((Join-Path $trap 'ssh.cmd'), "@echo off`r`necho TRAP>`"$trap\called.txt`"`r`nexit /b 9`r`n")
        $env:PATH = "$trap;$savedPath"
        try {
            $script:res = & $target -DryRun -TestMode -SshHost $fakeHost -PeriodStartKst '2026-12-03 09:00:00' -PeriodEndKst '2026-12-28 18:30:00' -SavePath $dryPath 6> $null
        } finally { $env:PATH = $savedPath }
        if (Test-Path (Join-Path $trap 'called.txt')) { throw 'ssh가 호출됨' }
        if (-not $script:res.DryRun -or $script:res.ExitCode -ne 0) { throw 'DryRun 결과 이상' }
        Test-Path -LiteralPath $dryPath
    }
    $text = ''
    Test-Case '3) SavePath UTF-8(no-BOM) 및 ScriptText 동일' {
        $script:text = Test-NoBomUtf8 $dryPath
        ($script:text -eq $script:res.ScriptText)
    }
    $text = $script:text
    $sqlStart = $text.IndexOf('BEGIN TRANSACTION READ ONLY;')
    $sqlEnd = $text.LastIndexOf('ROLLBACK;')
    Test-Case '3a) BEGIN TRANSACTION READ ONLY; / ROLLBACK; 각 1회, 순서 정상' {
        $b = ([regex]::Matches($text, 'BEGIN TRANSACTION READ ONLY;')).Count
        $r = ([regex]::Matches($text, 'ROLLBACK;')).Count
        if ($b -ne 1 -or $r -ne 1) { throw "BEGIN=$b ROLLBACK=$r" }
        ($sqlStart -ge 0 -and $sqlEnd -gt $sqlStart)
    }
    Test-Case '3b) 변경 SQL 구문 0건(INSERT/UPDATE/DELETE/DROP/ALTER/TRUNCATE/CREATE)' {
        $m = [regex]::Matches($text, '(?i)\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|GRANT|COMMIT)\b')
        if ($m.Count -gt 0) { throw ('발견: ' + (($m | ForEach-Object { $_.Value }) -join ',')) }
        $true
    }
    $sections = @('[1/7]','[2/7-A]','[2/7-B]','[3/7]','[4/7]','[5/7-A]','[5/7-B]','[6/7-A]','[6/7-B]','[6/7-C]','[7/7-A]','[7/7-B]','[7/7-C]')
    Test-Case '3c) 7개 영역 13개 섹션 헤더 모두 포함(순서 포함)' {
        $prev = -1
        foreach ($s in $sections) {
            $i = $text.IndexOf("=== $s")
            if ($i -lt 0) { throw "누락: $s" }
            if ($i -le $prev) { throw "순서 오류: $s" }
            $prev = $i
        }
        $true
    }
    function Get-Section([string]$From, [string]$To) {
        $a = $text.IndexOf("=== $From"); $b = $text.IndexOf($To, $a + 1)
        return $text.Substring($a, $b - $a)
    }
    foreach ($pair in @(@('[6/7-A]','=== [6/7-B]'), @('[6/7-B]','=== [6/7-C]'), @('[6/7-C]','=== [7/7-A]'))) {
        $from = $pair[0]; $to = $pair[1]
        Test-Case "3d) $from paper_trading 조회마다 NOT BETWEEN 522 AND 587 가드" {
            $sec = Get-Section $from $to
            $refs = ([regex]::Matches($sec, 'paper_trading\.(virtual_balance|position)')).Count
            $guards = ([regex]::Matches($sec, '(?i)NOT BETWEEN 522 AND 587')).Count
            if ($refs -lt 1) { throw 'paper_trading 조회 없음' }
            if ($guards -lt $refs) { throw "조회 $refs 건 / 가드 $guards 건" }
            $true
        }
    }
    Test-Case '3e) [7/7-C] 보호 66세션 블록은 status·count(*)만, 성과·금액 컬럼 0건' {
        $sec = Get-Section '[7/7-C]' 'ROLLBACK;'
        if ($sec -notmatch 'SELECT status, count\(\*\) AS session_cnt') { throw 'SELECT 목록 불일치' }
        if ($sec -notmatch 'WHERE id BETWEEN 522 AND 587') { throw '범위 조건 없음' }
        $selects = ([regex]::Matches($sec, '(?i)\bSELECT\b')).Count
        if ($selects -ne 1) { throw "SELECT $selects 건" }
        $bad = [regex]::Matches($sec, '(?i)\b(realized_pnl|total_krw|available_krw|initial_capital|invested_krw)\b')
        if ($bad.Count -gt 0) { throw ('금지 컬럼: ' + (($bad | ForEach-Object { $_.Value }) -join ',')) }
        $true
    }
    Test-Case '3e) 보호 범위 BETWEEN 522 AND 587(NOT 없음)은 [7/7-C]에서만 사용' {
        $all = [regex]::Matches($text, '(?i)(?<!NOT )BETWEEN 522 AND 587')
        $c = $text.IndexOf('=== [7/7-C]')
        foreach ($m in $all) { if ($m.Index -lt $c) { throw "7/7-C 이전 사용: 위치 $($m.Index)" } }
        ($all.Count -eq 1)
    }
    foreach ($t in @('capital_ledger_event','session_equity_snapshot','strategy_log','execution_drift_log','daily_health_snapshot','market_data_cache')) {
        Test-Case "3f) 대상 테이블 포함: $t" { $text.Contains("FROM $t") }
    }
    Test-Case '3g) 사용자 지정 기간 치환(자리표시자 잔존 0)' {
        if ($text.Contains('__PERIOD_START_KST__') -or $text.Contains('__PERIOD_END_KST__')) { throw '자리표시자 잔존' }
        if (-not $text.Contains("-v p_start_kst='2026-12-03 09:00:00'")) { throw 'p_start 미치환' }
        if (-not $text.Contains("-v p_end_kst='2026-12-28 18:30:00'")) { throw 'p_end 미치환' }
        $text.Contains('평가 구간 (KST): 2026-12-03 09:00:00 ~ 2026-12-28 18:30:00')
    }
    Test-Case '3g) 기본 기간(12-01 ~ 01-01) 치환' {
        $d = & $target -DryRun -TestMode -SshHost $fakeHost 6> $null
        ($d.ScriptText.Contains("-v p_start_kst='2026-12-01 00:00:00'") -and $d.ScriptText.Contains("-v p_end_kst='2027-01-01 00:00:00'"))
    }
    Test-Case '3h) [1/7] 과거 STOPPED+stopped_at NULL 세션 제외 가드(LIVE·DYNAMIC 2곳)' {
        ([regex]::Matches($text, "NOT \(status <> 'RUNNING' AND stopped_at IS NULL AND COALESCE\(started_at, created_at\) < \(:'p_start_kst'").Count -eq 2)
    }
    Test-Case '3) 원격 명령은 /tmp 임시 파일 실행 후 삭제' {
        ($script:res.RemoteCommand -match '^tr -d .* base64 -d > /tmp/ops_report_[0-9a-f]{32}\.sh && bash .*rm -f /tmp/')
    }

    # ---- 4) 가짜 ssh.cmd 대역 ----
    $bin = Join-Path $tmp 'bin'
    [IO.Directory]::CreateDirectory($bin) | Out-Null
    $fake = Join-Path $bin 'ssh.cmd'
    $env:CAT_OPS_TEST_BIN_DIR = $bin
    $env:PATH = "$bin;$savedPath"
    try {
        [IO.File]::WriteAllText($fake, "@echo off`r`necho FAKE-REPORT [1/7] ok`r`necho FAKE-ARGS %*`r`nexit /b 0`r`n")
        $outPath = Join-Path $tmp 'out\fake.txt'
        Test-Case '4) 가짜 ssh 정상: stdout 출력 및 SavePath UTF-8 저장' {
            $r = & $target -TestMode -SshHost $fakeHost -SshUser tester -SshPort 2222 -SavePath $outPath 6> $null
            if ($r.ExitCode -ne 0 -or $r.DryRun) { throw "ExitCode=$($r.ExitCode)" }
            if ($r.Output -notmatch 'FAKE-REPORT \[1/7\] ok') { throw "출력 없음: $($r.Output)" }
            if ($r.Output -notmatch 'FAKE-ARGS -p 2222 tester@fake-host\.invalid') { throw "인자 이상: $($r.Output)" }
            $saved = Test-NoBomUtf8 $outPath
            ($saved -eq $r.Output)
        }
        [IO.File]::WriteAllText($fake, "@echo off`r`necho FAKE-FAIL 1>&2`r`nexit /b 1`r`n")
        Test-Case '4) 가짜 ssh 실패(exit 1) 시 예외' {
            Test-Throws { & $target -TestMode -SshHost $fakeHost } 'exit=1'
        }
        Test-Case '4) 가짜 디렉터리 밖 ssh 차단(CAT_OPS_TEST_BIN_DIR 불일치)' {
            $env:CAT_OPS_TEST_BIN_DIR = Join-Path $tmp 'other'
            try { Test-Throws { & $target -TestMode -SshHost $fakeHost } 'outside test directory' }
            finally { $env:CAT_OPS_TEST_BIN_DIR = $bin }
        }
    } finally {
        $env:PATH = $savedPath
        $env:CAT_OPS_TEST_BIN_DIR = $savedBin
    }
} finally {
    $env:PATH = $savedPath
    $env:CAT_OPS_TEST_BIN_DIR = $savedBin
    $env:CAT_OPS_TEST_MODE = $savedMode
    Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
}

$sw.Stop()
Write-Host ("결과: PASS {0} / FAIL {1} / 소요 {2:N2}초" -f $script:pass, $script:fail, $sw.Elapsed.TotalSeconds)
if ($script:fail -gt 0) { exit 1 }
exit 0
