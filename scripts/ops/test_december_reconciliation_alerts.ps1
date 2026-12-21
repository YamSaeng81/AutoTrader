<#
.SYNOPSIS
    12월 알림 전달·실거래 정산 대조 1-SSH 점검 스크립트 오프라인 회귀 테스트 (실제 SSH 0회).
#>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$sw = [Diagnostics.Stopwatch]::StartNew()
$script:pass = 0
$script:fail = 0

function Test-Case {
    param([string]$Name, [scriptblock]$Body)
    try {
        $ok = & $Body
        if ($ok -eq $false) { throw 'assertion returned false' }
        $script:pass++
        Write-Host "[PASS] $Name"
    } catch {
        $script:fail++
        Write-Host "[FAIL] $Name :: $($_.Exception.Message)" -ForegroundColor Red
    }
}

function Test-Throws {
    param([scriptblock]$Body, [string]$Pattern)
    try {
        & $Body | Out-Null
        return $false
    } catch {
        if ($Pattern -and $_.Exception.Message -notmatch $Pattern) {
            throw "예외 메시지 불일치: '$($_.Exception.Message)' (기대: $Pattern)"
        }
        return $true
    }
}

$target = (Resolve-Path (Join-Path $PSScriptRoot 'verify_december_reconciliation_and_alerts_readonly.ps1')).Path
$self = $MyInvocation.MyCommand.Path
$strictUtf8 = New-Object System.Text.UTF8Encoding($false, $true)
$fakeHost = 'fake-host.invalid'
$tmp = Join-Path ([IO.Path]::GetTempPath()) ('dec_recon_test_' + [Guid]::NewGuid().ToString('N'))
[IO.Directory]::CreateDirectory($tmp) | Out-Null

$savedPath = $env:PATH
$savedBin = $env:CAT_OPS_TEST_BIN_DIR
$savedMode = $env:CAT_OPS_TEST_MODE

try {
    foreach ($f in @($target, $self)) {
        $leaf = Split-Path -Leaf $f
        Test-Case "1) UTF-8 BOM: $leaf" {
            $b = [IO.File]::ReadAllBytes($f)
            ($b.Length -ge 3 -and $b[0] -eq 239 -and $b[1] -eq 187 -and $b[2] -eq 191)
        }
        Test-Case "1) PS 5.1 파서 오류 0건: $leaf" {
            $t = $null; $e = $null
            [void][Management.Automation.Language.Parser]::ParseFile($f, [ref]$t, [ref]$e)
            ($e.Count -eq 0)
        }
    }

    Test-Case '2) 잘못된 PeriodStartKst 형식 거절' {
        Test-Throws { & $target -DryRun -TestMode -SshHost $fakeHost -PeriodStartKst "2026-12-01'; DROP TABLE--" } 'PeriodStartKst'
    }
    Test-Case '2) LookbackHours 범위(0, 999) 거절' {
        (Test-Throws { & $target -DryRun -TestMode -SshHost $fakeHost -LookbackHours 0 } 'LookbackHours') -and
        (Test-Throws { & $target -DryRun -TestMode -SshHost $fakeHost -LookbackHours 999 } 'LookbackHours')
    }
    Test-Case '2) -TestMode 운영 호스트 차단' {
        Test-Throws { & $target -DryRun -TestMode -SshHost 'yhpapa.iptime.org' } 'Production target forbidden'
    }

    $dryPath = Join-Path $tmp 'dry.sh'
    $res = & $target -DryRun -TestMode -SshHost $fakeHost -PeriodStartKst '2026-12-02 00:00:00' -LookbackHours 48 -SavePath $dryPath 6> $null
    $text = [IO.File]::ReadAllText($dryPath, $strictUtf8)

    Test-Case '3) DryRun 정상(SSH 0회) 및 SavePath UTF-8(no-BOM) 저장' {
        $b = [IO.File]::ReadAllBytes($dryPath)
        $noBom = -not ($b.Length -ge 3 -and $b[0] -eq 239 -and $b[1] -eq 187 -and $b[2] -eq 191)
        ($res.ExitCode -eq 0 -and $res.DryRun -and $noBom -and $text -eq $res.ScriptText)
    }
    Test-Case '3a) BEGIN TRANSACTION READ ONLY; / ROLLBACK; 각 1회' {
        ([regex]::Matches($text, '(?m)^BEGIN TRANSACTION READ ONLY;$').Count -eq 1) -and
        ([regex]::Matches($text, '(?m)^ROLLBACK;$').Count -eq 1)
    }
    Test-Case '3b) 변경 SQL 구문 0건' {
        ($text -notmatch '(?i)\b(INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM|DROP\s+TABLE|ALTER\s+TABLE|TRUNCATE\s+TABLE|CREATE\s+TABLE)\b')
    }
    Test-Case '3c) paper_trading 스키마 미조회(보호 66세션 원천 비접촉)' {
        ($text -notmatch 'paper_trading\.')
    }
    Test-Case '3d) 필수 5개 테이블 포함' {
        $all = $true
        foreach ($tbl in @('telegram_notification_log','position','capital_ledger_event','order_settlement_discrepancy','position_cleanup','daily_health_snapshot')) {
            if (-not $text.Contains($tbl)) { $all = $false }
        }
        $all
    }
    Test-Case '3e) 파라미터 치환 완료(자리표시자 0)' {
        (-not $text.Contains('__PERIOD_START_KST__')) -and (-not $text.Contains('__LOOKBACK_HOURS__')) -and
        $text.Contains("-v p_start_kst='2026-12-02 00:00:00'") -and $text.Contains("-v lookback_h='48'")
    }

    $bin = Join-Path $tmp 'bin'
    [IO.Directory]::CreateDirectory($bin) | Out-Null
    $fake = Join-Path $bin 'ssh.cmd'
    $env:CAT_OPS_TEST_BIN_DIR = $bin
    $env:PATH = "$bin;$savedPath"
    try {
        [IO.File]::WriteAllText($fake, "@echo off`r`necho FAKE-RECON [1/5-A] ok`r`nexit /b 0`r`n")
        $outPath = Join-Path $tmp 'out.txt'
        Test-Case '4) 가짜 ssh 정상 실행 및 SavePath 저장' {
            $r = & $target -TestMode -SshHost $fakeHost -SavePath $outPath 6> $null
            ($r.ExitCode -eq 0 -and $r.Output -match 'FAKE-RECON' -and ([IO.File]::ReadAllText($outPath, $strictUtf8) -eq $r.Output))
        }
        [IO.File]::WriteAllText($fake, "@echo off`r`necho FAKE-ERR 1>&2`r`nexit /b 1`r`n")
        Test-Case '4) 가짜 ssh 실패(exit 1) 시 예외' {
            Test-Throws { & $target -TestMode -SshHost $fakeHost } 'exit=1'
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
Write-Host ("FD04_RECON PASS {0} / FAIL {1} ({2:N2}s)" -f $script:pass, $script:fail, $sw.Elapsed.TotalSeconds)
if ($script:fail -gt 0) { exit 1 }
exit 0
