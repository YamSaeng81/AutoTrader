# FD08 단위/회귀: 실제 SSH를 실행하지 않는다.
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'lib/ops_exec_guard.ps1')
$script:passed = 0; $script:failed = 0
function Check([string]$Name, [scriptblock]$Body) {
    try { & $Body; $script:passed++; Write-Output "PASS $Name" }
    catch { $script:failed++; Write-Output "FAIL ${Name}: $_" }
}
function Require($Value, [string]$Message = 'Assertion failed') { if (-not $Value) { throw $Message } }
function Reject([scriptblock]$Body) { $caught=$false; try { & $Body } catch { $caught=$true }; Require $caught 'Expected rejection' }
$temp = Join-Path ([IO.Path]::GetTempPath()) ('fd08-' + [Guid]::NewGuid().ToString('N'))
[IO.Directory]::CreateDirectory($temp) | Out-Null
$oldPath=$env:PATH; $oldMode=$env:CAT_OPS_TEST_MODE; $oldBin=$env:CAT_OPS_TEST_BIN_DIR; $oldProd=$env:PROD_SSH_HOST
try {
    $env:CAT_OPS_TEST_MODE='1'; $env:PROD_SSH_HOST='env-prod.invalid'
    $bin=Join-Path $temp 'bin'; [IO.Directory]::CreateDirectory($bin) | Out-Null
    $marker=Join-Path $temp 'ssh-called'
    [IO.File]::WriteAllText((Join-Path $bin 'ssh.cmd'), "@echo off`r`necho called>>`"$marker`"`r`necho fake-output`r`nexit /b 0`r`n")
    $env:PATH="$bin;$oldPath"; $env:CAT_OPS_TEST_BIN_DIR=$bin
    Check 'valid target' { Assert-OpsTargetSafe fake-test-host.invalid tester 22 }
    Check 'invalid host' { Reject { Assert-OpsTargetSafe 'bad;host' tester 22 } }
    Check 'invalid user' { Reject { Assert-OpsTargetSafe fake-test-host.invalid '-x user' 22 } }
    Check 'port zero' { Reject { Assert-OpsTargetSafe fake-test-host.invalid tester 0 } }
    Check 'port overflow' { Reject { Assert-OpsTargetSafe fake-test-host.invalid tester 65536 } }
    foreach ($prod in @('yhpapa.iptime.org','cat-prod','env-prod.invalid','CAT-PROD.')) {
        Check "blocked $prod" { Reject { Invoke-OpsRemoteBashReadOnly -ScriptText 'true' -SshHost $prod -SshUser tester -SshPort 22 } }
    }
    Check 'explicit TestMode' { $env:CAT_OPS_TEST_MODE='0'; try { Reject { Assert-OpsTargetSafe cat-prod tester 22 -TestMode } } finally { $env:CAT_OPS_TEST_MODE='1' } }
    Check 'real ssh resolution rejected' { $env:PATH=$oldPath; try { Reject { Assert-OpsFakeBinaryInPath ssh } } finally { $env:PATH="$bin;$oldPath" } }
    Check 'fake ssh allowed' { Assert-OpsFakeBinaryInPath ssh }
    Check 'fake docker allowed' { Copy-Item (Join-Path $bin 'ssh.cmd') (Join-Path $bin 'docker.cmd'); Assert-OpsFakeBinaryInPath docker }
    Check 'untrusted directory rejected' { Reject { Assert-OpsFakeBinaryInPath ssh -ExpectedDirectory (Join-Path $temp 'elsewhere') } }
    Check 'DryRun zero SSH and metadata' {
        $r=Invoke-OpsRemoteBashReadOnly -ScriptText 'echo 한글' -SshHost fake-test-host.invalid -SshUser tester -DryRun
        Require ($r.DryRun -and $r.ReadOnly -and $r.ExitCode -eq 0 -and $r.ExecutedAtKst -match '\+09:00')
        Require (-not (Test-Path $marker)); Require ($r.RemoteCommand -match "tr -d")
    }
    Check 'unsafe remote temp rejected' { Reject { Invoke-OpsRemoteBashReadOnly -ScriptText true -SshHost fake-test-host.invalid -SshUser tester -RemoteTempPath '/tmp/x;evil' -DryRun } }
    Check 'relative UTF8 report with automatic directory' {
        Push-Location $temp
        try {
            $saved=Save-OpsReportUtf8 -Path 'nested/report.txt' -Text '한글 보고서'
            Require ([IO.File]::ReadAllText($saved) -eq '한글 보고서')
            $bytes=[IO.File]::ReadAllBytes($saved); Require (-not ($bytes[0] -eq 239 -and $bytes[1] -eq 187 -and $bytes[2] -eq 191))
        } finally { Pop-Location }
    }
    Check 'weekly DryRun zero SSH and SQL contract' {
        $r=& (Join-Path $PSScriptRoot 'report_forward_weekly_prod.ps1') -SshHost fake-test-host.invalid -DryRun
        Require ($r.DryRun -and $r.ReadOnly)
        $body=$r.ScriptText.TrimEnd("`n")
        $hash=[BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($body))).Replace('-','').ToLower()
        Require ($hash -eq '7fc383d1c805ee842063950b65caf49baaab19ed2e5b111bdcd97e51525d8643') 'Original remote body checksum changed'
        foreach ($token in @('BEGIN TRANSACTION READ ONLY;','ROLLBACK;','NOT BETWEEN 522 AND 587','전향 모의 통합 주간 리포트')) { Require ($r.ScriptText.Contains($token)) }
        Require (-not (Test-Path $marker))
    }
    Check 'weekly production DryRun with test mode off' {
        $env:CAT_OPS_TEST_MODE='0'
        try {
            $r=& (Join-Path $PSScriptRoot 'report_forward_weekly_prod.ps1') -DryRun
            Require ($r.Host -eq 'yhpapa.iptime.org' -and $r.DryRun)
            Require (-not (Test-Path $marker))
        } finally { $env:CAT_OPS_TEST_MODE='1' }
    }
    Check 'weekly default prod blocked in test mode' { Reject { & (Join-Path $PSScriptRoot 'report_forward_weekly_prod.ps1') -DryRun }; Require (-not (Test-Path $marker)) }
    # Windows PowerShell 자체 파서로 전수 검사하되 기존 파일의 BOM 결함은 별도로 보고한다.
    Check 'PS5.1 parser and changed-file Korean BOM' {
        $legacyMissing=@(); $parseErrors=@(); $count=0; $korean=0
        $owned=@('report_forward_weekly_prod.ps1','test_ops_exec_guard.ps1','ops_exec_guard.ps1')
        $files=@(Get-ChildItem $PSScriptRoot -Filter '*.ps1' -File) + @(Get-ChildItem (Join-Path $PSScriptRoot 'lib') -Filter '*.ps1' -File)
        foreach ($f in $files) {
            $count++; $tokens=$null; $errors=$null
            $null=[Management.Automation.Language.Parser]::ParseFile($f.FullName,[ref]$tokens,[ref]$errors)
            if ($errors.Count) { $parseErrors += $f.Name + ': ' + (($errors | ForEach-Object { $_.Message }) -join '; ') }
            $text=[IO.File]::ReadAllText($f.FullName); $bytes=[IO.File]::ReadAllBytes($f.FullName)
            if ($text -match '[가-힣]') {
                $korean++
                if (-not ($bytes.Length -ge 3 -and $bytes[0] -eq 239 -and $bytes[1] -eq 187 -and $bytes[2] -eq 191)) {
                    if ($owned -contains $f.Name) { throw "Changed file missing BOM: $($f.Name)" }
                    $legacyMissing += $f.Name
                }
            }
        }
        Write-Output "BOM_SCAN files=$count Korean=$korean legacyMissing=$($legacyMissing.Count) parserErrors=$($parseErrors.Count) PS=$($PSVersionTable.PSVersion)"
        foreach ($item in $legacyMissing) { Write-Output "LEGACY_BOM_MISSING $item" }
        foreach ($item in $parseErrors) { Write-Output "PARSER_ERROR $item" }
        Require ($parseErrors.Count -eq 0) 'PS5.1 parser errors detected'
    }
    $bashCandidates=@('C:\Program Files\Git\bin\bash.exe','C:\Program Files\Git\usr\bin\bash.exe')
    $bash=$bashCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $bash) { $b=Get-Command bash -ErrorAction SilentlyContinue; if ($b) { $bash=$b.Source } }
    if ($bash) {
        Check 'Bash guard unit tests' {
            $guard=(Join-Path $PSScriptRoot 'lib/ops_exec_guard.sh').Replace('\','/')
            $bashText=@"
set -eu
source '$guard'
export CAT_OPS_TEST_MODE=1
ops_assert_non_prod_host fake-test-host.invalid
if ops_assert_non_prod_host cat-prod; then exit 11; fi
if ops_assert_non_prod_host yhpapa.iptime.org; then exit 12; fi
export PROD_SSH_HOST=env-prod.invalid
if ops_assert_non_prod_host env-prod.invalid; then exit 13; fi
work=`$(mktemp -d)
trap 'rm -rf "`$work"' EXIT
mkdir "`$work/bin"
printf '#!/bin/sh\nexit 99\n' > "`$work/bin/ssh"
chmod +x "`$work/bin/ssh"
old_path=`$PATH
ops_prepend_test_bin_dir "`$work/bin"
ops_assert_fake_ssh "`$work/bin"
PATH=/usr/bin:/bin
if ops_assert_fake_ssh "`$work/bin"; then exit 14; fi
if ops_prepend_test_bin_dir 'C:\missing\fd08'; then exit 15; fi
PATH=`$old_path
if command -v cygpath >/dev/null; then
 win=`$(cygpath -w "`$work/bin")
 ops_prepend_test_bin_dir "`$win"
 ops_assert_fake_ssh "`$work/bin"
fi
# Force conversion unavailable even on Git Bash.
cygpath() { return 1; }
if ops_prepend_test_bin_dir 'C:\fake\bin'; then exit 16; fi
printf 'BASH_PASS host/path/system-ssh/conversion\n'
"@
            $scriptFile=Join-Path $temp 'bash-test.sh'
            [IO.File]::WriteAllText($scriptFile,($bashText -replace "`r`n","`n"),(New-Object Text.UTF8Encoding($false)))
            & $bash $scriptFile.Replace('\','/')
            Require ($LASTEXITCODE -eq 0) "Bash failed: $LASTEXITCODE"
        }
    } else { Write-Output 'SKIP Bash unavailable' }
    Check 'entire suite zero SSH' { Require (-not (Test-Path $marker)) }
} finally {
    $env:PATH=$oldPath; $env:CAT_OPS_TEST_MODE=$oldMode; $env:CAT_OPS_TEST_BIN_DIR=$oldBin; $env:PROD_SSH_HOST=$oldProd
    if (Test-Path $temp) { Remove-Item -LiteralPath $temp -Recurse -Force }
}
Write-Output "RESULT passed=$script:passed failed=$script:failed"
if ($script:failed) { exit 1 }