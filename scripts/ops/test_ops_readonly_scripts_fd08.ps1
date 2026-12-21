# FD08 잔여 운영 읽기 스크립트 3종 오프라인 회귀: 실제 SSH 0회(가짜 ssh.cmd 만 허용).
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'lib/ops_exec_guard.ps1')
Initialize-OpsUtf8Console
$script:passed = 0; $script:failed = 0
function Check([string]$Name, [scriptblock]$Body) {
    try { & $Body; $script:passed++; Write-Output "PASS $Name" }
    catch { $script:failed++; Write-Output "FAIL ${Name}: $_" }
}
function Require($Value, [string]$Message = 'Assertion failed') { if (-not $Value) { throw $Message } }
function Get-Sha256Hex([string]$Text) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return [BitConverter]::ToString($sha.ComputeHash((New-Object System.Text.UTF8Encoding($false)).GetBytes($Text))).Replace('-','').ToLower() } finally { $sha.Dispose() }
}

# 원격 본문(here-string) 원문 체크섬: 변경 전 HEAD 20e16347 기준(LF, verify 는 __HOURS__=48 치환).
$targets = @(
    @{ Name='verify_prod_health_readonly.ps1'; Hash='f599d9c0e5c243fd30a999f3ad2591657eab61078bb67e5b28827454098cf885'; Tokens=@('NOT BETWEEN 522 AND 587','WHERE id BETWEEN 522 AND 587') },
    @{ Name='report_alpha6_h4_forward_prod.ps1'; Hash='d3647bbdca5e80b4b9dc8fc46da612b7595ec9309bd1e7a57076556ebd6b5393'; Tokens=@('NOT BETWEEN 522 AND 587') },
    @{ Name='check_strategy_usage_readonly.ps1'; Hash='c83e7e88eb74df74e263768e497aa289f1b0f211ab7bfaafa685fd295932cf5b'; Tokens=@('522') }
)

$temp = Join-Path ([IO.Path]::GetTempPath()) ('fd08-ro3-' + [Guid]::NewGuid().ToString('N'))
[IO.Directory]::CreateDirectory($temp) | Out-Null
$bin = Join-Path $temp 'bin'; [IO.Directory]::CreateDirectory($bin) | Out-Null
$marker = Join-Path $temp 'ssh-called'
[IO.File]::WriteAllText((Join-Path $bin 'ssh.cmd'), "@echo off`r`necho called>>`"$marker`"`r`nmore >nul`r`necho FAKE_SSH_OK`r`nif defined FAKE_SSH_EXIT exit /b %FAKE_SSH_EXIT%`r`nexit /b 0`r`n")
$psExe = Join-Path $PSHOME 'powershell.exe'
$oldPath=$env:PATH; $oldMode=$env:CAT_OPS_TEST_MODE; $oldBin=$env:CAT_OPS_TEST_BIN_DIR; $oldExit=$env:FAKE_SSH_EXIT

function Invoke-Child([string]$Script, [string[]]$ArgList) {
    $prev = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    try { $out = & $psExe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot $Script) @ArgList 2>&1; $code = $LASTEXITCODE } finally { $ErrorActionPreference = $prev }
    return [pscustomobject]@{ Code=$code; Text=(($out | ForEach-Object { "$_" }) -join "`n") }
}

try {
    $env:CAT_OPS_TEST_MODE='1'; $env:CAT_OPS_TEST_BIN_DIR=$bin; $env:PATH="$bin;$oldPath"
    foreach ($t in $targets) {
        $scriptName = $t.Name; $path = Join-Path $PSScriptRoot $scriptName
        Check "$scriptName UTF-8 BOM" { $b=[IO.File]::ReadAllBytes($path); Require ($b[0] -eq 0xEF -and $b[1] -eq 0xBB -and $b[2] -eq 0xBF) }
        Check "$scriptName PS5.1 parser 0 errors" {
            $tok=$null; $err=$null; [void][Management.Automation.Language.Parser]::ParseFile($path, [ref]$tok, [ref]$err)
            Require ($err.Count -eq 0) ("parse errors: " + ($err -join '; '))
        }
        Check "$scriptName uses FD08 guard, no OutputEncoding assignment, no direct ssh" {
            $src=[IO.File]::ReadAllText($path)
            foreach ($fn in @('lib/ops_exec_guard.ps1','Invoke-OpsRemoteBashReadOnly','Assert-OpsTargetSafe','Initialize-OpsUtf8Console','Save-OpsReportUtf8','[switch]$DryRun','[switch]$TestMode')) { Require ($src.Contains($fn)) "missing $fn" }
            Require ($src -notmatch '(?m)^\s*\$OutputEncoding\s*=') 'OutputEncoding assignment'
            Require ($src -notmatch '&\s*ssh\b') 'direct ssh call'
        }
        Check "$scriptName DryRun: SSH 0, body checksum, READ ONLY+ROLLBACK, protected 66 guard" {
            if (Test-Path $marker) { Remove-Item $marker }
            $save = Join-Path $temp ("dry-" + $scriptName + ".txt")
            $r = Invoke-Child $scriptName @('-SshHost','fake-test-host.invalid','-SshUser','tester','-DryRun','-TestMode','-SavePath',$save)
            Require ($r.Code -eq 0) "exit $($r.Code): $($r.Text)"
            Require (-not (Test-Path $marker)) 'ssh was called in DryRun'
            $body = [IO.File]::ReadAllText($save)
            Require ((Get-Sha256Hex ($body.TrimEnd("`n"))) -eq $t.Hash) 'remote body checksum changed'
            foreach ($tok in @('BEGIN TRANSACTION READ ONLY;','ROLLBACK;') + $t.Tokens) { Require ($body.Contains($tok)) "missing $tok" }
            Require ($body.IndexOf('BEGIN TRANSACTION READ ONLY;') -lt $body.LastIndexOf('ROLLBACK;'))
            Require ($body -notmatch '(?im)^\s*(COMMIT|INSERT|UPDATE|DELETE|ALTER|DROP|TRUNCATE)\b') 'write statement'
        }
        Check "$scriptName TestMode blocks production host (DryRun too, SSH 0)" {
            if (Test-Path $marker) { Remove-Item $marker }
            foreach ($h in @('yhpapa.iptime.org','cat-prod')) {
                $r = Invoke-Child $scriptName @('-SshHost',$h,'-DryRun','-TestMode')
                Require ($r.Code -ne 0 -and $r.Text -match 'Production target forbidden') "not blocked: $h"
            }
            $r = Invoke-Child $scriptName @('-SshHost','bad;host','-DryRun')
            Require ($r.Code -ne 0) 'invalid host accepted'
            Require (-not (Test-Path $marker))
        }
        Check "$scriptName fake ssh success path" {
            if (Test-Path $marker) { Remove-Item $marker }
            $env:FAKE_SSH_EXIT=''
            $save = Join-Path $temp ("ok-" + $scriptName + ".txt")
            $r = Invoke-Child $scriptName @('-SshHost','fake-test-host.invalid','-SshUser','tester','-SshPort','2222','-TestMode','-SavePath',$save)
            Require ($r.Code -eq 0) "exit $($r.Code): $($r.Text)"
            Require (Test-Path $marker) 'fake ssh not called'
            Require (([IO.File]::ReadAllLines($marker)).Count -eq 1) 'ssh called more than once'
            Require ([IO.File]::ReadAllText($save).Contains('FAKE_SSH_OK'))
        }
        Check "$scriptName fake ssh failure path propagates exit code" {
            $env:FAKE_SSH_EXIT='7'
            try { $r = Invoke-Child $scriptName @('-SshHost','fake-test-host.invalid','-SshUser','tester','-TestMode') } finally { $env:FAKE_SSH_EXIT='' }
            Require ($r.Code -eq 7) "exit $($r.Code)"
            Require ($r.Text -match '\[FAIL\]')
        }
    }
    Check 'verify -Hours substitution reaches remote body' {
        $save = Join-Path $temp 'hours80.txt'
        $r = Invoke-Child 'verify_prod_health_readonly.ps1' @('-SshHost','fake-test-host.invalid','-DryRun','-TestMode','-Hours','80','-SavePath',$save)
        Require ($r.Code -eq 0)
        $b=[IO.File]::ReadAllText($save); Require ($b.Contains("INTERVAL '80 hours'") -and -not $b.Contains('__HOURS__'))
    }
    Check 'fake ssh resolution outside test dir rejected' {
        $env:PATH=$oldPath
        try { $r = Invoke-Child 'check_strategy_usage_readonly.ps1' @('-SshHost','fake-test-host.invalid','-TestMode') ; Require ($r.Code -ne 0) } finally { $env:PATH="$bin;$oldPath" }
    }
} finally {
    $env:PATH=$oldPath; $env:CAT_OPS_TEST_MODE=$oldMode; $env:CAT_OPS_TEST_BIN_DIR=$oldBin; $env:FAKE_SSH_EXIT=$oldExit
    Remove-Item -Recurse -Force $temp -ErrorAction SilentlyContinue
}
Write-Output "RESULT passed=$script:passed failed=$script:failed"
if ($script:failed -gt 0) { exit 1 }
exit 0
